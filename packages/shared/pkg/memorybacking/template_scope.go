package memorybacking

import (
	"github.com/google/uuid"
	"os"
	"strings"
)

// ScopedTemplateTag isolates an API pool's build selection and publication.
// Unset leaves existing APIs unchanged; there is no fallback to legacy tags.
func ScopedTemplateTag(tag string) string {
	if _, err := uuid.Parse(tag); err == nil {
		return tag
	}
	prefix := os.Getenv("E2B_TEMPLATE_TAG_PREFIX")
	if prefix == "" || strings.HasPrefix(tag, prefix) {
		return tag
	}
	return prefix + tag
}

// VisibleTemplateTag filters another pool's tags and hides the storage prefix.
func VisibleTemplateTag(tag string) (string, bool) {
	prefix := os.Getenv("E2B_TEMPLATE_TAG_PREFIX")
	if prefix == "" {
		return tag, true
	}
	value, found := strings.CutPrefix(tag, prefix)
	return value, found
}

// TemplateTagPrefix is nil for the legacy API, preserving existing SQL behavior.
func TemplateTagPrefix() *string {
	value := os.Getenv("E2B_TEMPLATE_TAG_PREFIX")
	if value == "" {
		return nil
	}
	return &value
}
