#!/bin/bash

#
# Copyright (C) 2023 Nethesis S.r.l.
# SPDX-License-Identifier: GPL-3.0-or-later
#

# Terminate on error
set -e

# Prepare variables for later use
images=()
# The image will be pushed to GitHub container registry
repobase="${REPOBASE:-ghcr.io/geniusdynamics}"
# Configure the image name
reponame="inbuxa-admin"
# Node.js 25+ no longer ships Corepack, install it from npm
# renovate: datasource=npm packageName=corepack
corepack_version=0.36.0

# Create a new empty container image
container=$(buildah from scratch)

# Reuse the module's Node builder.
if ! buildah containers --format "{{.ContainerName}}" | grep -qx nodebuilder-inbuxa-admin; then
    echo "Pulling NodeJS runtime..."
    buildah from --name nodebuilder-inbuxa-admin -v "${PWD}:/usr/src:Z" docker.io/library/node:26.13.1-slim
    buildah run nodebuilder-inbuxa-admin sh -c "npm install -g corepack@${corepack_version} && corepack enable"
fi

echo "Build static UI files with node..."
buildah run \
    --workingdir=/usr/src/ui \
    --env="NODE_OPTIONS=--openssl-legacy-provider" \
    nodebuilder-inbuxa-admin \
    sh -c "yarn install --immutable && yarn build"

# Add imageroot directory to the container image
buildah add "${container}" imageroot /imageroot
buildah add "${container}" ui/dist /ui
# Traefik reaches the rootless console through one loopback port.
buildah config --entrypoint=/ \
    --label="org.nethserver.authorizations=traefik@node:routeadm inbuxa-server@any:reader" \
    --label="org.nethserver.tcp-ports-demand=1" \
    --label="org.nethserver.rootfull=0" \
    --label="org.nethserver.min-core=3.20.1" \
    --label="org.nethserver.images=registry.coffeylabs.org/inbuxa/inbuxa-admin:2026.10.26.9@sha256:46bd6a71f35eb3cbb9d2438c142d7d173b327a112e59b8a4a0bb94a9e1c8f87b" \
    "${container}"
# Commit the image
buildah commit "${container}" "${repobase}/${reponame}"
buildah rm "${container}"

# Append the image URL to the images array
images+=("${repobase}/${reponame}")

# Setup CI when pushing to Github. 
# Warning! docker::// protocol expects lowercase letters (,,)
if [[ -n "${CI}" ]]; then
    # Set output value for Github Actions
    printf "images=%s\n" "${images[*],,}" >> "${GITHUB_OUTPUT}"
else
    # Just print info for manual push
    printf "Publish the images with:\n\n"
    for image in "${images[@],,}"; do printf "  buildah push %s docker://%s:%s\n" "${image}" "${image}" "${IMAGETAG:-latest}" ; done
    printf "\n"
fi
