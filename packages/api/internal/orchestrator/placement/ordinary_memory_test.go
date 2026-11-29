package placement

import (
	"github.com/e2b-dev/infra/packages/api/internal/api"
	"github.com/e2b-dev/infra/packages/api/internal/orchestrator/nodemanager"
	"github.com/stretchr/testify/require"
	"testing"
)

func TestOrdinaryPoolDeclarationAndPressureAdmission(t *testing.T) {
	t.Setenv("E2B_MEMORY_BACKING", "ordinary")
	t.Setenv("E2B_MEMORY_BUDGET_MIB", "8192")
	const gib = uint64(1 << 30)
	request := nodemanager.SandboxResources{CPUs: 2, MiBMemory: 4096}
	node := nodemanager.NewTestNode("pilot", api.NodeStatusReady, 0, 8,
		nodemanager.WithMemoryTotalBytes(12*gib), nodemanager.WithMemoryUsedBytes(2*gib), nodemanager.WithAllocatedMemoryBytes(12*gib))
	require.True(t, NodeSatisfiesMemory(node, request, MemoryRequirement{}), "fourth 4GiB guest fits 2x 8GiB budget")
	node.PlacementMetrics.StartPlacingIf("fourth", request, func() bool { return true })
	require.False(t, NodeSatisfiesMemory(node, request, MemoryRequirement{}), "fifth is refused including in-flight declaration")
	pressured := nodemanager.NewTestNode("pressure", api.NodeStatusReady, 0, 8,
		nodemanager.WithMemoryTotalBytes(12*gib), nodemanager.WithMemoryUsedBytes(9*gib))
	require.False(t, NodeSatisfiesMemory(pressured, request, MemoryRequirement{}), "resident pressure stops admission before declaration cap")
	t.Setenv("E2B_MEMORY_BUDGET_MIB", "invalid")
	require.False(t, NodeSatisfiesMemory(node, request, MemoryRequirement{}), "missing/invalid physical budget fails closed")
}

func TestOrdinaryPoolUsesObservedPressureNotOptimisticDeclarations(t *testing.T) {
	t.Setenv("E2B_MEMORY_BACKING", "ordinary")
	t.Setenv("E2B_MEMORY_BUDGET_MIB", "8192")
	const gib = uint64(1 << 30)
	node := nodemanager.NewTestNode("pilot", api.NodeStatusReady, 0, 8,
		nodemanager.WithMemoryTotalBytes(12*gib), nodemanager.WithMemoryUsedBytes(gib))
	r := nodemanager.SandboxResources{MiBMemory: 4096}
	for i := 0; i < 4; i++ {
		require.True(t, NodeSatisfiesMemory(node, r, MemoryRequirement{}))
		node.OptimisticAdd(r)
	}
	require.Equal(t, gib, node.Metrics().MemoryObservedUsedBytes)
	require.False(t, NodeSatisfiesMemory(node, r, MemoryRequirement{}))
}

func TestOrdinaryPressureOverrideIsBounded(t *testing.T) {
	t.Setenv("E2B_MEMORY_BACKING", "ordinary")
	t.Setenv("E2B_MEMORY_BUDGET_MIB", "8192")
	t.Setenv("E2B_MEMORY_PRESSURE_PERCENT", "85")
	const gib = uint64(1 << 30)
	n := nodemanager.NewTestNode("pilot", api.NodeStatusReady, 0, 8, nodemanager.WithMemoryTotalBytes(12*gib), nodemanager.WithMemoryUsedBytes(10*gib))
	r := nodemanager.SandboxResources{MiBMemory: 4096}
	require.True(t, NodeSatisfiesMemory(n, r, MemoryRequirement{}))
	t.Setenv("E2B_MEMORY_PRESSURE_PERCENT", "95")
	require.False(t, NodeSatisfiesMemory(n, r, MemoryRequirement{}))
}
