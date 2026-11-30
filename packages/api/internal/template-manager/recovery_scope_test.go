package template_manager

import (
	"github.com/e2b-dev/infra/packages/db/pkg/testutils"
	"github.com/e2b-dev/infra/packages/db/queries"
	"github.com/google/uuid"
	"github.com/stretchr/testify/require"
	"testing"
	"time"
)

func TestBuildRecoverySeparatesPoolsIncludingOldUnassignedBuilds(t *testing.T) {
	db := testutils.SetupDatabase(t)
	ctx := t.Context()
	team := testutils.CreateTestTeam(t, db)
	prefix := "production_ordinary-v1-"
	expected := map[string][]uuid.UUID{}
	for _, pool := range []string{"legacy", "ordinary"} {
		for _, status := range []string{"waiting", "building", "uploaded"} {
			tid := testutils.CreateTestTemplate(t, db, team)
			bid := testutils.CreateTestBuild(t, ctx, db, tid, status)
			tag := "productionXordinary-v1-default"
			if pool == "ordinary" {
				tag = prefix + tag
			}
			testutils.CreateTestBuildAssignment(t, ctx, db, tid, bid, tag)
			if status == "waiting" {
				require.NoError(t, db.SqlcClient.TestsRawSQL(ctx, "UPDATE env_builds SET cluster_node_id=NULL,created_at=$2 WHERE id=$1", bid, time.Now().Add(-41*time.Minute)))
			}
			if status != "uploaded" {
				expected[pool] = append(expected[pool], bid)
			}
		}
	}
	for _, tc := range []struct {
		name  string
		scope queries.GetInProgressTemplateBuildsParams
		want  []uuid.UUID
	}{
		{"production", queries.GetInProgressTemplateBuildsParams{TagPrefix: &prefix}, expected["ordinary"]},
		{"pilot", queries.GetInProgressTemplateBuildsParams{ExcludeTagPrefix: &prefix}, expected["legacy"]},
		{"legacy-unconfigured", queries.GetInProgressTemplateBuildsParams{}, append(expected["ordinary"], expected["legacy"]...)},
	} {
		t.Run(tc.name, func(t *testing.T) {
			rows, err := db.SqlcClient.GetInProgressTemplateBuilds(ctx, tc.scope)
			require.NoError(t, err)
			ids := make([]uuid.UUID, 0, len(rows))
			for _, r := range rows {
				ids = append(ids, r.EnvBuild.ID)
			}
			require.ElementsMatch(t, tc.want, ids)
		})
	}
}
