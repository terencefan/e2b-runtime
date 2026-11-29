//go:build linux

package nbd

import (
	"bytes"
	"context"
	"encoding/binary"
	"github.com/e2b-dev/infra/packages/shared/pkg/logger"
	"github.com/stretchr/testify/require"
	"io"
	"net"
	"strconv"
	"sync"
	"testing"
	"time"
)

type ordinaryMemoryProvider struct {
	mu   sync.Mutex
	data []byte
}

func (p *ordinaryMemoryProvider) Size(context.Context) (int64, error) { return int64(len(p.data)), nil }
func (p *ordinaryMemoryProvider) ReadAt(_ context.Context, b []byte, off int64) (int, error) {
	p.mu.Lock()
	defer p.mu.Unlock()
	return copy(b, p.data[off:]), nil
}
func (p *ordinaryMemoryProvider) WriteAt(b []byte, off int64) (int, error) {
	p.mu.Lock()
	defer p.mu.Unlock()
	return copy(p.data[off:], b), nil
}
func (p *ordinaryMemoryProvider) WriteZeroesAt(off, length int64) (int, error) {
	p.mu.Lock()
	defer p.mu.Unlock()
	clear(p.data[off : off+length])
	return int(length), nil
}

func TestOrdinaryStagingBufferPreservesLargeWireWrites(t *testing.T) {
	t.Setenv("E2B_MEMORY_BACKING", "ordinary")
	for _, size := range []int{96*1024 + 7, 4*1024*1024 + 29} {
		t.Run(strconv.Itoa(size), func(t *testing.T) {
			client, server := net.Pipe()
			defer client.Close()
			defer server.Close()
			require.NoError(t, client.SetDeadline(time.Now().Add(10*time.Second)))
			provider := &ordinaryMemoryProvider{data: make([]byte, size)}
			dispatch := NewDispatch(server, provider, false, logger.L())
			done := make(chan error, 1)
			go func() { done <- dispatch.Handle(t.Context()) }()
			payload := bytes.Repeat([]byte{0x53}, size)
			payload[0] = 0x31
			payload[size-1] = 0x72
			_, err := client.Write(append(nbdRequest(NBDCmdWrite, 1, 0, uint32(size)), payload...))
			require.NoError(t, err)
			response := make([]byte, 16)
			_, err = io.ReadFull(client, response)
			require.NoError(t, err)
			require.Equal(t, uint32(0), binary.BigEndian.Uint32(response[4:8]))
			_, err = client.Write(nbdRequest(NBDCmdRead, 2, 0, uint32(size)))
			require.NoError(t, err)
			_, err = io.ReadFull(client, response)
			require.NoError(t, err)
			require.Equal(t, uint64(2), binary.BigEndian.Uint64(response[8:16]))
			actual := make([]byte, size)
			_, err = io.ReadFull(client, actual)
			require.NoError(t, err)
			require.Equal(t, payload, actual)
			_, err = client.Write(nbdRequest(NBDCmdDisconnect, 3, 0, 0))
			require.NoError(t, err)
			require.NoError(t, <-done)
			dispatch.Drain()
		})
	}
}
