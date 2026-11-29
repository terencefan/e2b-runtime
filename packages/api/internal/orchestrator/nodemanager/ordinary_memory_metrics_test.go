package nodemanager

import (
	"github.com/e2b-dev/infra/packages/api/internal/api"
	"github.com/stretchr/testify/require"
	"testing"
)

func TestOrdinaryAPIMetricReportsObservedPhysicalUse(t *testing.T) {
	t.Setenv("E2B_MEMORY_BACKING", "ordinary")
	const gib = uint64(1 << 30)
	node := NewTestNode("pilot", api.NodeStatusReady, 0, 4, WithMemoryUsedBytes(gib), WithMemoryTotalBytes(12*gib))
	node.OptimisticAdd(SandboxResources{MiBMemory: 4096})
	require.Equal(t, 4*gib, node.GetAPIMetric().AllocatedMemoryBytes)
	require.Equal(t, gib, node.GetAPIMetric().MemoryUsedBytes)
	require.Equal(t, 5*gib, node.Metrics().MemoryUsedBytes)
	t.Setenv("E2B_MEMORY_BACKING", "")
	require.Equal(t, 5*gib, node.GetAPIMetric().MemoryUsedBytes, "legacy view is preserved outside the opt-in pool")
}
