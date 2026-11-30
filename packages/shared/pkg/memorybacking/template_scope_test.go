package memorybacking

import (
	"github.com/stretchr/testify/require"
	"testing"
)

func TestScopedTagsSeparatePoolsAndExplicitBuildReferences(t *testing.T) {
	refs := []string{"default", "c2-m4096-d15360-r5"}
	t.Setenv("E2B_TEMPLATE_TAG_PREFIX", "")
	for _, ref := range refs {
		require.Equal(t, ref, ScopedTemplateTag(ref))
	}
	t.Setenv("E2B_TEMPLATE_TAG_PREFIX", "production-ordinary-v1-")
	for _, ref := range refs {
		scoped := ScopedTemplateTag(ref)
		require.Equal(t, "production-ordinary-v1-"+ref, scoped)
		require.Equal(t, scoped, ScopedTemplateTag(scoped))
	}
	explicit := "5328f299-0352-46d5-92b0-a3411142fbe6"
	require.Equal(t, explicit, ScopedTemplateTag(explicit), "explicit builds remain exact references; runtime validates their backing")
	visible, ok := VisibleTemplateTag("production-ordinary-v1-default")
	require.True(t, ok)
	require.Equal(t, "default", visible)
	_, ok = VisibleTemplateTag("default")
	require.False(t, ok, "legacy pool tags are not listed by a scoped API")
}
