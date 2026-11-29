package nodemanager_test

import (
	"github.com/e2b-dev/infra/packages/api/internal/api"
	"github.com/e2b-dev/infra/packages/api/internal/orchestrator/nodemanager"
	"github.com/e2b-dev/infra/packages/api/internal/orchestrator/placement"
	"github.com/e2b-dev/infra/packages/api/internal/sandbox/sandboxtypes"
	"github.com/stretchr/testify/require"
	"testing"
)

func TestOrdinaryStoredSandboxRemovalBalancesPlacement(t *testing.T) {
	t.Setenv("E2B_MEMORY_BACKING", "ordinary")
	t.Setenv("E2B_MEMORY_BUDGET_MIB", "8192")
	const gib = uint64(1 << 30)
	node := nodemanager.NewTestNode("ordinary", api.NodeStatusReady, 0, 8, nodemanager.WithMemoryTotalBytes(12*gib), nodemanager.WithMemoryUsedBytes(gib))
	before := node.Metrics()
	created := nodemanager.SandboxResources{CPUs: 2, MiBMemory: 4096, HugePages: false}
	node.OptimisticAdd(created)
	stored := sandboxtypes.Sandbox{VCpu: 2, RamMB: 4096}.ToNodeSandbox()
	restored := nodemanager.SandboxResources{CPUs: stored.VCpu, MiBMemory: stored.RamMB, HugePages: stored.HugePages}
	require.True(t, placement.NodeSatisfiesMemory(node, restored, placement.MemoryRequirement{}), "stored ordinary resources remain admissible on an ordinary target")
	node.OptimisticRemove(t.Context(), restored)
	after := node.Metrics()
	require.Equal(t, before.MemoryAllocatedBytes, after.MemoryAllocatedBytes)
	require.Equal(t, before.CpuAllocated, after.CpuAllocated)
	require.Equal(t, before.MemoryObservedUsedBytes, after.MemoryObservedUsedBytes, "deletion must not invent physical reclamation")
}
