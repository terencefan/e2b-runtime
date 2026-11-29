package handlers

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	analyticscollector "github.com/e2b-dev/infra/packages/api/internal/analytics_collector"
	"github.com/e2b-dev/infra/packages/api/internal/api"
	templatecache "github.com/e2b-dev/infra/packages/api/internal/cache/templates"
	"github.com/e2b-dev/infra/packages/auth/pkg/auth"
	authtypes "github.com/e2b-dev/infra/packages/auth/pkg/types"
	"github.com/e2b-dev/infra/packages/db/pkg/testutils"
	dbtypes "github.com/e2b-dev/infra/packages/db/pkg/types"
	"github.com/e2b-dev/infra/packages/db/queries"
	redisutils "github.com/e2b-dev/infra/packages/shared/pkg/redis"
	"github.com/gin-gonic/gin"
	"github.com/stretchr/testify/require"
)

func TestScopedTemplateTagReadsAreConsistent(t *testing.T) {
	t.Setenv("E2B_TEMPLATE_TAG_PREFIX", "production-ordinary-v1-")
	db := testutils.SetupDatabase(t)
	ctx := t.Context()
	team := testutils.CreateTestTeam(t, db)
	template := testutils.CreateTestTemplate(t, db, team)
	legacy := testutils.CreateTestBuild(t, ctx, db, template, "ready")
	ordinary := testutils.CreateTestBuild(t, ctx, db, template, "ready")
	insertTemplateTagAssignment(t, ctx, db, template, legacy, "default", time.Now())
	require.False(t, callTagExistsHandler(t, ctx, db, team, template, "default").Exists)
	require.Zero(t, callTagCountHandler(t, ctx, db, team, template).Total)
	for _, tag := range []string{"default", "release"} {
		insertTemplateTagAssignment(t, ctx, db, template, ordinary, "production-ordinary-v1-"+tag, time.Now())
	}
	require.True(t, callTagExistsHandler(t, ctx, db, team, template, "default").Exists)
	require.EqualValues(t, 2, callTagCountHandler(t, ctx, db, team, template).Total)
	history := callTagAssignmentsHandler(t, ctx, db, team, template, "default", api.GetTemplatesTemplateIDTagsTagAssignmentsParams{})
	require.Len(t, history.Data, 1)
	require.Equal(t, ordinary, history.Data[0].BuildId)
	sort := api.GetTemplatesTemplateIDTagsGroupsParamsSort(api.TagGroupsSortNameAsc)
	limit := api.TagGroupsLimit(1)
	first := callTagGroupsHandler(t, ctx, db, team, template, api.GetTemplatesTemplateIDTagsGroupsParams{Sort: &sort, TagsLimit: &limit})
	require.Len(t, first.Tags, 1)
	require.Equal(t, "default", first.Tags[0].Tag)
	require.NotNil(t, first.NextCursor)
	second := callTagGroupsHandler(t, ctx, db, team, template, api.GetTemplatesTemplateIDTagsGroupsParams{Sort: &sort, TagsLimit: &limit, TagsCursor: first.NextCursor})
	require.Len(t, second.Tags, 1)
	require.Equal(t, "release", second.Tags[0].Tag)
	require.Nil(t, second.NextCursor)
	search := "production"
	filtered := callTagGroupsHandler(t, ctx, db, team, template, api.GetTemplatesTemplateIDTagsGroupsParams{Search: &search})
	require.Empty(t, filtered.Tags, "search must use the public tag, not its storage prefix")
}

func TestScopedTemplatePromotionAndDeletionPreservePilotTags(t *testing.T) {
	t.Setenv("E2B_TEMPLATE_TAG_PREFIX", "production-ordinary-v1-")
	db := testutils.SetupDatabase(t)
	ctx := t.Context()
	redis := redisutils.SetupInstance(t)
	team := testutils.CreateTestTeam(t, db)
	template := testutils.CreateTestTemplate(t, db, team)
	legacy := testutils.CreateTestBuild(t, ctx, db, template, "ready")
	ordinary := testutils.CreateTestBuild(t, ctx, db, template, "ready")
	insertTemplateTagAssignment(t, ctx, db, template, ordinary, "production-ordinary-v1-candidate", time.Now())
	for _, tag := range []string{"default", "release"} {
		insertTemplateTagAssignment(t, ctx, db, template, legacy, tag, time.Now())
	}
	posthog, err := analyticscollector.NewPosthogClient(ctx, "")
	require.NoError(t, err)
	cache := templatecache.NewTemplateCache(db.SqlcClient, redis)
	t.Cleanup(func() { require.NoError(t, cache.Close(context.WithoutCancel(ctx))) })
	store := &APIStore{sqlcDB: db.SqlcClient, templateCache: cache, posthog: posthog}
	call := func(method, body string) *httptest.ResponseRecorder {
		recorder := httptest.NewRecorder()
		c, _ := gin.CreateTestContext(recorder)
		c.Request = httptest.NewRequestWithContext(ctx, method, "/templates/tags", strings.NewReader(body))
		c.Request.Header.Set("Content-Type", "application/json")
		auth.SetTeamInfoForTest(t, c, &authtypes.Team{Team: &dbtypes.Team{ID: team}})
		if method == http.MethodPost {
			store.PostTemplatesTags(c)
		} else {
			store.DeleteTemplatesTags(c)
		}
		c.Writer.WriteHeaderNow()
		return recorder
	}
	response := call(http.MethodPost, fmt.Sprintf(`{"target":%q,"tags":["default","release"]}`, template+":"+ordinary.String()))
	require.Equal(t, http.StatusCreated, response.Code, response.Body.String())
	var promoted api.AssignedTemplateTags
	require.NoError(t, json.Unmarshal(response.Body.Bytes(), &promoted))
	require.ElementsMatch(t, []string{"default", "release"}, promoted.Tags)
	for _, tag := range []string{"default", "release"} {
		raw := tag
		row, err := db.SqlcClient.GetTemplateWithBuildByTag(ctx, queries.GetTemplateWithBuildByTagParams{TemplateID: template, Tag: &raw})
		require.NoError(t, err)
		require.Equal(t, legacy, row.EnvBuild.ID)
	}
	response = call(http.MethodDelete, fmt.Sprintf(`{"name":%q,"tags":["release"]}`, template))
	require.Equal(t, http.StatusNoContent, response.Code, response.Body.String())
	raw := "release"
	row, err := db.SqlcClient.GetTemplateWithBuildByTag(ctx, queries.GetTemplateWithBuildByTagParams{TemplateID: template, Tag: &raw})
	require.NoError(t, err)
	require.Equal(t, legacy, row.EnvBuild.ID)
	require.False(t, callTagExistsHandler(t, ctx, db, team, template, "release").Exists)
}
