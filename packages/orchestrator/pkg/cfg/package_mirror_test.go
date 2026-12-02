//go:build linux

package cfg

import (
	"github.com/stretchr/testify/require"
	"testing"
)

func TestTemplatePackageMirrorURL(t *testing.T) {
	for _, u := range []string{"ftp://nexus.example/repository", "https://user:password@nexus.example/repository", "https://nexus.example/repository?token=secret", "https://nexus.example/repository#fragment", "nexus.example"} {
		c := BuilderConfig{TemplatePackageMirrorURL: u}
		require.Error(t, loadTemplatePackageMirror(&c))
	}
	c := BuilderConfig{TemplatePackageMirrorURL: "https://nexus.example/repository/"}
	require.NoError(t, loadTemplatePackageMirror(&c))
	require.Equal(t, "https://nexus.example/repository", c.TemplatePackageMirrorURL)
	c = BuilderConfig{TemplatePackageMirrorURL: "https://nexus.example/repository", TemplatePackageMirrorCAFile: "/does/not/exist"}
	require.Error(t, loadTemplatePackageMirror(&c))
}
