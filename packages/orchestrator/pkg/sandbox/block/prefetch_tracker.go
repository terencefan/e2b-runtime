package block

import (
	"maps"
	"sync"
	"sync/atomic"

	"github.com/e2b-dev/infra/packages/shared/pkg/memorybacking"
	"github.com/e2b-dev/infra/packages/shared/pkg/storage/header"
)

// PrefetchData contains block access data for prefetch mapping.
type PrefetchData struct {
	// BlockEntries contains metadata for each block index
	BlockEntries map[uint64]PrefetchBlockEntry
	// BlockSize is the size of each block in bytes
	BlockSize int64
}

// AccessType represents the type of access that caused a block to be loaded.
type AccessType string

const (
	// Read indicates a block loaded by a read operation.
	Read AccessType = "read"
	// Write indicates a block loaded by a write operation.
	Write AccessType = "write"
	// Prefetch indicates a proactively prefetched block, not a real fault.
	Prefetch AccessType = "prefetch"
)

// BlockEntry holds metadata about a tracked block.
type PrefetchBlockEntry struct {
	Index      uint64
	Order      uint64
	AccessType AccessType
}

const prefetchChunkEntries = 1024

// Ordinary 4KiB pages need one compact word, not a map allocation per page.
// Low two bits encode access; the rest preserve exact first-access order.
type prefetchChunk [prefetchChunkEntries]uint64

type PrefetchTracker struct {
	compact map[uint64]*prefetchChunk
	mu      sync.RWMutex

	blockSize int64

	// blockEntries stores metadata for each block index
	blockEntries map[uint64]PrefetchBlockEntry
	// orderCounter tracks the next order number to assign
	orderCounter uint64

	isTracking atomic.Bool
}

func NewPrefetchTracker(blockSize int64) *PrefetchTracker {
	t := &PrefetchTracker{
		blockSize:    blockSize,
		blockEntries: make(map[uint64]PrefetchBlockEntry),
		orderCounter: 1,
	}
	if blockSize == 4096 && memorybacking.Ordinary() {
		t.compact = make(map[uint64]*prefetchChunk)
	}
	t.isTracking.Store(!memorybacking.DemandOnly())

	return t
}

// Add adds an offset to the tracker with metadata about the access.
func (t *PrefetchTracker) Add(off int64, accessType AccessType) {
	if !t.isTracking.Load() {
		return
	}

	t.mu.Lock()
	defer t.mu.Unlock()

	idx := uint64(header.BlockIdx(off, t.blockSize))

	if _, ok := t.blockEntries[idx]; ok {
		return
	}
	if t.compact != nil {
		key, slot := idx/prefetchChunkEntries, idx%prefetchChunkEntries
		chunk := t.compact[key]
		if chunk != nil && chunk[slot] != 0 {
			return
		}
		var kind uint64
		switch accessType {
		case Read:
			kind = 1
		case Write:
			kind = 2
		case Prefetch:
			kind = 3
		}
		if kind != 0 {
			if chunk == nil {
				chunk = new(prefetchChunk)
				t.compact[key] = chunk
			}
			chunk[slot] = t.orderCounter<<2 | kind
			t.orderCounter++
			return
		}
	}
	// Preserve arbitrary AccessType values in the original representation.
	t.blockEntries[idx] = PrefetchBlockEntry{Index: idx, Order: t.orderCounter, AccessType: accessType}
	t.orderCounter++

}

func (t *PrefetchTracker) PrefetchData() PrefetchData {
	// Stop tracking new blocks, only optimization as we don't need to track blocks after the prefetch data is collected.
	// There might be a race condition with the lock, but we don't care.
	t.isTracking.Store(false)

	t.mu.RLock()
	defer t.mu.RUnlock()

	result := make(map[uint64]PrefetchBlockEntry, int(t.orderCounter-1))
	maps.Copy(result, t.blockEntries)
	for key, chunk := range t.compact {
		for slot, word := range chunk {
			if word == 0 {
				continue
			}
			var access AccessType
			switch word & 3 {
			case 1:
				access = Read
			case 2:
				access = Write
			case 3:
				access = Prefetch
			}
			idx := key*prefetchChunkEntries + uint64(slot)
			result[idx] = PrefetchBlockEntry{Index: idx, Order: word >> 2, AccessType: access}
		}
	}

	return PrefetchData{
		BlockEntries: result,
		BlockSize:    t.blockSize,
	}
}
