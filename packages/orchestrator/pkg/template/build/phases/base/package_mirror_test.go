//go:build linux

package base

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/stretchr/testify/require"
)

func TestPackageMirrorRewritesSources(t *testing.T) {
	for _, tc := range []struct{ name, id, path, input, want string }{
		{"ubuntu-list", "ubuntu", "etc/apt/sources.list", "deb http://archive.ubuntu.com/ubuntu jammy main\ndeb http://security.ubuntu.com/ubuntu jammy-security main\n", "deb https://nexus.example/repository/ubuntu-archive/ jammy main\ndeb https://nexus.example/repository/ubuntu-archive/ jammy-security main\n"},
		{"ubuntu-deb822", "ubuntu", "etc/apt/sources.list.d/ubuntu.sources", "Types: deb\nURIs: http://archive.ubuntu.com/ubuntu/\nSuites: noble noble-updates\nComponents: main\nSigned-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n", "Types: deb\nURIs: https://nexus.example/repository/ubuntu-archive/\nSuites: noble noble-updates\nComponents: main\nSigned-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n"},
		{"ubuntu-country-mirror", "ubuntu", "etc/apt/sources.list", "deb https://us.archive.ubuntu.com/ubuntu/ focal main\n", "deb https://nexus.example/repository/ubuntu-archive/ focal main\n"},
		{"ubuntu-old-release", "ubuntu", "etc/apt/sources.list", "deb https://old-releases.ubuntu.com/ubuntu/ xenial main\n", "deb https://nexus.example/repository/ubuntu-old-releases/ xenial main\n"},
		{"alpine-version-and-tags", "alpine", "etc/apk/repositories", "https://dl-cdn.alpinelinux.org/alpine/v3.18/main\n@edge https://dl-cdn.alpinelinux.org/alpine/edge/community\n", "https://nexus.example/repository/alpine-public/v3.18/main\n@edge https://nexus.example/repository/alpine-public/edge/community\n"},
		{"private-apt-unchanged", "ubuntu", "etc/apt/sources.list", "deb https://private.example/packages stable main\ndeb file:/opt/offline ./\n", "deb https://private.example/packages stable main\ndeb file:/opt/offline ./\n"},
		{"debian-unchanged", "debian", "etc/apt/sources.list", "deb https://deb.debian.org/debian bookworm main\n", "deb https://deb.debian.org/debian bookworm main\n"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			script, err := getProvisionScript(context.Background(), ProvisionScriptParams{PackageMirrorURL: "https://nexus.example/repository"})
			require.NoError(t, err)
			start := strings.Index(script, "# Route supported image package sources")
			end := strings.Index(script, "# Persist the resolved identity")
			require.Greater(t, start, 0)
			require.Greater(t, end, start)
			script = script[start:end]
			root := t.TempDir()
			for _, dir := range []string{"etc/apt/sources.list.d", "etc/apk"} {
				require.NoError(t, os.MkdirAll(filepath.Join(root, dir), 0755))
			}
			input := filepath.Join(root, tc.path)
			require.NoError(t, os.WriteFile(input, []byte(tc.input), 0644))
			script = strings.ReplaceAll(script, "/etc/", root+"/etc/")
			script = strings.ReplaceAll(script, "/usr/local/", root+"/usr/local/")
			cmd := exec.Command("sh", "-eu")
			cmd.Stdin = strings.NewReader(script)
			cmd.Env = append(os.Environ(), "E2B_DISTRO_ID="+tc.id, "E2B_ID_LIKE=")
			out, err := cmd.CombinedOutput()
			require.NoError(t, err, string(out))
			got, err := os.ReadFile(input)
			require.NoError(t, err)
			require.Equal(t, tc.want, string(got))
		})
	}
}

func TestPackageMirrorCacheIsolation(t *testing.T) {
	c := envdMemoryContext(false, 4096)
	old := testLayerKey(c)
	c.BuilderConfig.TemplatePackageMirrorURL = "https://nexus.example/repository"
	mirrored := testLayerKey(c)
	require.NotEqual(t, old, mirrored)
	c.BuilderConfig.TemplatePackageMirrorCA = "rotated CA"
	require.NotEqual(t, mirrored, testLayerKey(c))
	require.Equal(t, old, testLayerKey(fromTemplate(c)), "derived templates inherit the parent's rootfs, without pretending to rewrite it")
}
