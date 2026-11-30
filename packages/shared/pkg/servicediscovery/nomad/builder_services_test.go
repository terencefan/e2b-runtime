package nomad

import (
	nomadapi "github.com/hashicorp/nomad/api"
	"github.com/stretchr/testify/require"
	"testing"
)

func TestBuilderServicesKeepRestartedAllocationIdentities(t *testing.T) {
	client := newNomadServicesMock(t, map[string][]*nomadapi.ServiceRegistration{
		"ordinary-builder": {
			{NodeID: "same-node", AllocID: "old-allocation", Address: "10.0.0.1", Port: 5008},
			{NodeID: "same-node", AllocID: "new-allocation", Address: "10.0.0.1", Port: 5008},
			{NodeID: "same-node", AllocID: "new-allocation", Address: "10.0.0.1", Port: 5008},
		},
		"legacy-builder": {{NodeID: "legacy-node", AllocID: "legacy-alloc", Address: "10.0.0.2", Port: 5008}},
	})
	instances, err := NewBuilderServices(client, []string{"ordinary-builder"}).ListInstances(t.Context())
	require.NoError(t, err)
	require.Len(t, instances, 2)
	require.Equal(t, "old-allocation", instances[0].WorkloadID)
	require.Equal(t, "new-allocation", instances[1].WorkloadID)
	require.Equal(t, "same-node", instances[1].NodeID)
}

func TestBuilderServicesRefuseMissingAllocationIdentity(t *testing.T) {
	client := newNomadServicesMock(t, map[string][]*nomadapi.ServiceRegistration{"ordinary-builder": {{NodeID: "node", Address: "10.0.0.1", Port: 5008}}})
	_, err := NewBuilderServices(client, []string{"ordinary-builder"}).ListInstances(t.Context())
	require.ErrorContains(t, err, "allocation identity")
}
