package clusters

import (
	"github.com/e2b-dev/infra/packages/shared/pkg/machineinfo"
	"github.com/stretchr/testify/require"
	"testing"
)

func TestBuildDispatchRestrictionPreservesInflightLookup(t *testing.T) {
	t.Setenv("E2B_TEMPLATE_BUILD_NODE_IDS", "pilot")
	production := builderOn("production", "old")
	pilot := builderOn("pilot", "new")
	c := clusterWithInstances(t, production, pilot)
	for range 20 {
		got, err := c.GetAvailableTemplateBuilder(t.Context(), machineinfo.MachineInfo{}, nil)
		require.NoError(t, err)
		require.Same(t, pilot, got)
	}
	got, err := c.GetTemplateBuilderByNodeID("production")
	require.NoError(t, err)
	require.Same(t, production, got)
	// An explicit empty list must not fall back to another healthy machine.
	t.Setenv("E2B_TEMPLATE_BUILD_NODE_IDS", "")
	_, err = c.GetAvailableTemplateBuilder(t.Context(), machineinfo.MachineInfo{}, nil)
	require.ErrorIs(t, err, ErrAvailableTemplateBuilderNotFound)
}
