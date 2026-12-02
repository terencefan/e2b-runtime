# Route supported image package sources through the configured Nexus raw caches.
# The raw repositories preserve vendor-signed APT/APK indexes unchanged.
case "$E2B_DISTRO_ID $E2B_ID_LIKE" in
    ubuntu*|*" ubuntu"*|alpine*)
        E2B_PACKAGE_MIRROR={{ shellQuote .PackageMirrorURL }}
        E2B_PACKAGE_MIRROR_CA={{ shellQuote .PackageMirrorCA }}
        E2B_PACKAGE_MIRROR_HOST=$(printf '%s' "$E2B_PACKAGE_MIRROR" | sed 's,^[a-z]*://,,;s,/.*,,;s,:[0-9]*$,,')
        # Never send the internal cache through a base image's public proxy.
        export no_proxy="${no_proxy:-},$E2B_PACKAGE_MIRROR_HOST"
        export NO_PROXY="${NO_PROXY:-},$E2B_PACKAGE_MIRROR_HOST"
        if [ -n "$E2B_PACKAGE_MIRROR_CA" ]; then
            mkdir -p /usr/local/share/ca-certificates /etc/ssl/certs
            printf '%s\n' "$E2B_PACKAGE_MIRROR_CA" >/usr/local/share/ca-certificates/e2b-package-mirror.crt
            # Bootstrap TLS before the image's CA package is installed/refreshed.
            cat /usr/local/share/ca-certificates/e2b-package-mirror.crt >>/etc/ssl/certs/ca-certificates.crt
        fi
        case "$E2B_DISTRO_ID $E2B_ID_LIKE" in
            ubuntu*|*" ubuntu"*)
                for source in /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
                    [ -f "$source" ] || continue
                    # Handle legacy sources.list and modern Deb822 URIs alike.
                    sed -i -E \
                      -e "s#https?://([[:alnum:]-]+\\.)?archive\\.ubuntu\\.com/ubuntu/?#$E2B_PACKAGE_MIRROR/ubuntu-archive/#g" \
                      -e "s#https?://security\\.ubuntu\\.com/ubuntu/?#$E2B_PACKAGE_MIRROR/ubuntu-archive/#g" \
                      -e "s#https?://old-releases\\.ubuntu\\.com/ubuntu/?#$E2B_PACKAGE_MIRROR/ubuntu-old-releases/#g" "$source"
                done
                mkdir -p /etc/apt/apt.conf.d
                printf 'Acquire::http::Proxy::%s "DIRECT";\nAcquire::https::Proxy::%s "DIRECT";\n' "$E2B_PACKAGE_MIRROR_HOST" "$E2B_PACKAGE_MIRROR_HOST" >/etc/apt/apt.conf.d/99-e2b-package-mirror
                ;;
            alpine*)
                if [ ! -f /etc/apk/repositories ]; then
                    echo "Alpine package mirror requires /etc/apk/repositories" >&2
                    exit 1
                fi
                sed -i -E "s#https?://(dl-cdn[.]alpinelinux[.]org|dl-[0-9]+[.]alpinelinux[.]org|mirrors[.]aliyun[.]com|mirrors[.]tuna[.]tsinghua[.]edu[.]cn|mirrors[.]ustc[.]edu[.]cn)/alpine/#$E2B_PACKAGE_MIRROR/alpine-public/#g" /etc/apk/repositories
                ;;
        esac
        echo "Standard package sources configured for $E2B_PACKAGE_MIRROR"
        ;;
esac
