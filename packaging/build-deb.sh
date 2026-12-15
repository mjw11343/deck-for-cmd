#!/usr/bin/env bash
set -euo pipefail

VERSION="0.2.0"
PKG_NAME="deck-for-cmd_${VERSION}_all"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${ROOT_DIR}/build/${PKG_NAME}"

rm -rf "${BUILD_DIR}"
mkdir -p \
    "${BUILD_DIR}/DEBIAN" \
    "${BUILD_DIR}/usr/bin" \
    "${BUILD_DIR}/usr/lib/deck-for-cmd/deck_for_cmd" \
    "${BUILD_DIR}/usr/share/applications" \
    "${BUILD_DIR}/usr/share/doc/deck-for-cmd" \
    "${BUILD_DIR}/usr/share/gnome-shell/extensions/deck-for-cmd@local" \
    "${BUILD_DIR}/etc/apt/apt.conf.d"

# Control & maintainer scripts
cp "${ROOT_DIR}/debian/control" "${BUILD_DIR}/DEBIAN/control"
cp "${ROOT_DIR}/debian/postinst" "${BUILD_DIR}/DEBIAN/postinst"
cp "${ROOT_DIR}/debian/prerm" "${BUILD_DIR}/DEBIAN/prerm"
chmod 0755 "${BUILD_DIR}/DEBIAN/postinst" "${BUILD_DIR}/DEBIAN/prerm"

# Executables
cp "${ROOT_DIR}/bin/deck-for-cmd" "${BUILD_DIR}/usr/bin/deck-for-cmd"
cp "${ROOT_DIR}/bin/deck-for-cmd-indexer" "${BUILD_DIR}/usr/bin/deck-for-cmd-indexer"
chmod 0755 "${BUILD_DIR}/usr/bin/deck-for-cmd" "${BUILD_DIR}/usr/bin/deck-for-cmd-indexer"

# Python library
cp "${ROOT_DIR}"/deck_for_cmd/*.py "${BUILD_DIR}/usr/lib/deck-for-cmd/deck_for_cmd/"

# Desktop entry, GNOME top-bar extension, apt hook, and docs
cp "${ROOT_DIR}/packaging/deck-for-cmd.desktop" "${BUILD_DIR}/usr/share/applications/deck-for-cmd.desktop"
cp "${ROOT_DIR}/packaging/gnome-extension/deck-for-cmd@local/metadata.json" \
    "${BUILD_DIR}/usr/share/gnome-shell/extensions/deck-for-cmd@local/metadata.json"
cp "${ROOT_DIR}/packaging/gnome-extension/deck-for-cmd@local/extension.js" \
    "${BUILD_DIR}/usr/share/gnome-shell/extensions/deck-for-cmd@local/extension.js"
cp "${ROOT_DIR}/packaging/90deck-for-cmd-refresh" "${BUILD_DIR}/etc/apt/apt.conf.d/90deck-for-cmd-refresh"
cp "${ROOT_DIR}/packaging/shell-hook.sh" "${BUILD_DIR}/usr/share/doc/deck-for-cmd/shell-hook.sh"
cp "${ROOT_DIR}/packaging/setup-shortcut.sh" "${BUILD_DIR}/usr/share/doc/deck-for-cmd/setup-shortcut.sh"
chmod 0755 "${BUILD_DIR}/usr/share/doc/deck-for-cmd/setup-shortcut.sh"
cp "${ROOT_DIR}/packaging/launcher" "${ROOT_DIR}/packaging/user-setup.sh" "${BUILD_DIR}/usr/lib/deck-for-cmd/"
chmod 0755 "${BUILD_DIR}/usr/lib/deck-for-cmd/launcher" "${BUILD_DIR}/usr/lib/deck-for-cmd/user-setup.sh"
cp "${ROOT_DIR}/README.md" "${BUILD_DIR}/usr/share/doc/deck-for-cmd/README.md"

dpkg-deb --build --root-owner-group "${BUILD_DIR}" "${ROOT_DIR}/build/${PKG_NAME}.deb"
echo "Built: ${ROOT_DIR}/build/${PKG_NAME}.deb"
