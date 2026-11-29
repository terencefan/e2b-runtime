package block

import (
	"fmt"
	"github.com/stretchr/testify/require"
	"math/rand/v2"
	"testing"
	"unsafe"
)

func TestCompactPrefetchMatchesLegacy(t *testing.T) {
	t.Setenv("E2B_MEMORY_DEMAND_ONLY", "")
	t.Setenv("E2B_MEMORY_BACKING", "")
	legacy := NewPrefetchTracker(4096)
	t.Setenv("E2B_MEMORY_BACKING", "ordinary")
	compact := NewPrefetchTracker(4096)
	require.NotNil(t, compact.compact)
	rng := rand.New(rand.NewPCG(42, 19))
	accesses := []AccessType{Read, Write, Prefetch, "extension"}
	// Cross chunk boundaries, sparse far offsets, duplicates and arbitrary kinds.
	for i := 0; i < 30000; i++ {
		idx := int64(rng.IntN(8192))
		if i%71 == 0 {
			idx += 1 << 30
		}
		access := accesses[rng.IntN(len(accesses))]
		legacy.Add(idx*4096, access)
		compact.Add(idx*4096, access)
	}
	require.Equal(t, legacy.PrefetchData(), compact.PrefetchData())
	compact.Add(1<<40, Write)
	require.Equal(t, legacy.PrefetchData(), compact.PrefetchData(), "snapshot stops subsequent tracking")
	require.Nil(t, NewPrefetchTracker(2*1024*1024).compact, "huge-page representation unchanged")
}

func TestCompactPrefetchWorkingSetBudget(t *testing.T) {
	t.Setenv("E2B_MEMORY_DEMAND_ONLY", "")
	t.Setenv("E2B_MEMORY_BACKING", "ordinary")
	tracker := NewPrefetchTracker(4096)
	const pages = 2 * 1024 * 1024 * 1024 / 4096
	for i := 0; i < pages; i++ {
		tracker.Add(int64(i)*4096, Write)
	}
	require.Empty(t, tracker.blockEntries)
	require.Equal(t, pages/prefetchChunkEntries, len(tracker.compact))
	require.Equal(t, 4*1024*1024, len(tracker.compact)*int(unsafe.Sizeof(prefetchChunk{})), "2GiB payload uses4MiB of prefetch words")
	data := tracker.PrefetchData()
	require.Len(t, data.BlockEntries, pages)
	require.Equal(t, PrefetchBlockEntry{Index: pages - 1, Order: pages, AccessType: Write}, data.BlockEntries[pages-1])
}

func BenchmarkPrefetchTrackingHalfGuest(b *testing.B) {
	for _, ordinary := range []bool{false, true} {
		b.Run(fmt.Sprint(ordinary), func(b *testing.B) {
			if ordinary {
				b.Setenv("E2B_MEMORY_BACKING", "ordinary")
			} else {
				b.Setenv("E2B_MEMORY_BACKING", "")
			}
			b.ReportAllocs()
			for n := 0; n < b.N; n++ {
				tracker := NewPrefetchTracker(4096)
				for i := 0; i < 524288; i++ {
					tracker.Add(int64(i)*4096, Write)
				}
			}
		})
	}
}

func TestDemandOnlyDoesNotRetainAccessTrace(t *testing.T) {
	t.Setenv("E2B_MEMORY_BACKING", "ordinary")
	t.Setenv("E2B_MEMORY_DEMAND_ONLY", "true")
	tracker := NewPrefetchTracker(4096)
	for i := 0; i < 524288; i++ {
		tracker.Add(int64(i)*4096, Write)
	}
	data := tracker.PrefetchData()
	require.Empty(t, data.BlockEntries)
	require.Empty(t, tracker.compact)
	require.Equal(t, int64(4096), data.BlockSize)
}
