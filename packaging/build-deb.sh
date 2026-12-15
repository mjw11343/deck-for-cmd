#!/usr/bin/env bash
set -euo pipefail

VERSION="0.1.0"
PKG_NAME="cmddeck_${VERSION}_all"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${ROOT_DIR}/build/${PKG_NAME}"

rm -rf "${BUILD_DIR}"
mkdir -p \
    "${BUILD_DIR}/DEBIAN" \
    "${BUILD_DIR}/usr/bin" \
    "${BUILD_DIR}/usr/lib/cmddeck/cmddeck" \
    "${BUILD_DIR}/usr/share/applications" \
    "${BUILD_DIR}/usr/share/doc/cmddeck" \
    "${BUILD_DIR}/usr/share/gnome-shell/extensions/cmddeck@local" \
    "${BUILD_DIR}/etc/apt/apt.conf.d"

# Control & maintainer scripts
cp "${ROOT_DIR}/debian/control" "${BUILD_DIR}/DEBIAN/control"
cp "${ROOT_DIR}/debian/postinst" "${BUILD_DIR}/DEBIAN/postinst"
cp "${ROOT_DIR}/debian/prerm" "${BUILD_DIR}/DEBIAN/prerm"
chmod 0755 "${BUILD_DIR}/DEBIAN/postinst" "${BUILD_DIR}/DEBIAN/prerm"

# Executables
cp "${ROOT_DIR}/bin/cmddeck" "${BUILD_DIR}/usr/bin/cmddeck"
cp "${ROOT_DIR}/bin/cmddeck-indexer" "${BUILD_DIR}/usr/bin/cmddeck-indexer"
chmod 0755 "${BUILD_DIR}/usr/bin/cmddeck" "${BUILD_DIR}/usr/bin/cmddeck-indexer"

# Python library
cp "${ROOT_DIR}"/cmddeck/*.py "${BUILD_DIR}/usr/lib/cmddeck/cmddeck/"

# Desktop entry, GNOME top-bar extension, apt hook, and docs
cp "${ROOT_DIR}/packaging/cmddeck.desktop" "${BUILD_DIR}/usr/share/applications/cmddeck.desktop"
cp "${ROOT_DIR}/packaging/gnome-extension/cmddeck@local/metadata.json" \
    "${BUILD_DIR}/usr/share/gnome-shell/extensions/cmddeck@local/metadata.json"
cp "${ROOT_DIR}/packaging/gnome-extension/cmddeck@local/extension.js" \
    "${BUILD_DIR}/usr/share/gnome-shell/extensions/cmddeck@local/extension.js"
cp "${ROOT_DIR}/packaging/90cmddeck-refresh" "${BUILD_DIR}/etc/apt/apt.conf.d/90cmddeck-refresh"
cp "${ROOT_DIR}/packaging/shell-hook.sh" "${BUILD_DIR}/usr/share/doc/cmddeck/shell-hook.sh"
cp "${ROOT_DIR}/packaging/setup-shortcut.sh" "${BUILD_DIR}/usr/share/doc/cmddeck/setup-shortcut.sh"
chmod 0755 "${BUILD_DIR}/usr/share/doc/cmddeck/setup-shortcut.sh"
cp "${ROOT_DIR}/README.md" "${BUILD_DIR}/usr/share/doc/cmddeck/README.md"

dpkg-deb --build --root-owner-group "${BUILD_DIR}" "${ROOT_DIR}/build/${PKG_NAME}.deb"
echo "Built: ${ROOT_DIR}/build/${PKG_NAME}.deb"
