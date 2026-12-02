//go:build linux

package cfg

import (
	"crypto/x509"
	"fmt"
	"net/url"
	"os"
	"strings"
)

func loadTemplatePackageMirror(c *BuilderConfig) error {
	if c.TemplatePackageMirrorURL == "" {
		return nil
	}
	u, err := url.Parse(c.TemplatePackageMirrorURL)
	if err != nil || u.Hostname() == "" || (u.Scheme != "https" && u.Scheme != "http") || u.User != nil || u.RawQuery != "" || u.Fragment != "" {
		return fmt.Errorf("TEMPLATE_PACKAGE_MIRROR_URL must be an HTTP(S) repository base without credentials, query or fragment")
	}
	c.TemplatePackageMirrorURL = strings.TrimRight(c.TemplatePackageMirrorURL, "/")
	if c.TemplatePackageMirrorCAFile != "" {
		data, err := os.ReadFile(c.TemplatePackageMirrorCAFile)
		if err != nil {
			return fmt.Errorf("read template package mirror CA: %w", err)
		}
		if !x509.NewCertPool().AppendCertsFromPEM(data) {
			return fmt.Errorf("template package mirror CA is not PEM certificates")
		}
		c.TemplatePackageMirrorCA = string(data)
	}
	return nil
}
