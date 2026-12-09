#!/usr/bin/env bash
set -euo pipefail

badge=$1
expected_main=$2
branch=refs/heads/coverage-badge
main_ref=refs/heads/main

remote_main=$(git ls-remote --exit-code origin "$main_ref")
read -r main_sha _ <<< "$remote_main"
if [[ "$main_sha" != "$expected_main" ]]; then
    echo "Main has advanced; skipping the outdated coverage badge."
    exit 0
fi

parent=
if git ls-remote --exit-code --heads origin "$branch" > /dev/null; then
    git fetch --no-tags origin "$branch"
    parent=$(git rev-parse FETCH_HEAD)
else
    status=$?
    if [[ "$status" -ne 2 ]]; then
        exit "$status"
    fi
fi

index_dir=$(mktemp -d)
trap 'rm -f "$index_dir/index" "$index_dir/index.lock"; rmdir "$index_dir"' EXIT
export GIT_INDEX_FILE="$index_dir/index"
if [[ -n "$parent" ]]; then
    git read-tree "$parent"
else
    git read-tree --empty
fi
blob=$(git hash-object -w -- "$badge")
git update-index --add --cacheinfo "100644,$blob,coverage.svg"
tree=$(git write-tree)
if [[ -n "$parent" ]] && [[ "$tree" == "$(git rev-parse "$parent^{tree}")" ]]; then
    echo "Coverage badge is unchanged."
    exit 0
fi

if [[ -n "$parent" ]]; then
    commit=$(printf 'Update coverage badge\n' | git -c user.name='github-actions[bot]' \
        -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit-tree "$tree" -p "$parent")
else
    commit=$(printf 'Add coverage badge\n' | git -c user.name='github-actions[bot]' \
        -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit-tree "$tree")
fi
git push origin "$commit:$branch"
