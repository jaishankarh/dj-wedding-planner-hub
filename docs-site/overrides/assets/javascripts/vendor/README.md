# Vendored scripts of the docs site

The docs site's Content Security Policy allows only its own files (`security/headers.json`, Spec 0.2
#152), so the one library the theme would fetch from a CDN is committed here.

| File | Version | Source | SHA-256 |
| :-- | :-- | :-- | :-- |
| `mermaid.min.js` | 11.17.2 (MIT, `mermaid.LICENSE`) | `dist/mermaid.min.js` of the `mermaid` package on npm | `581ed7d74bd9048d0e3a91363927d72ef22942d7722546b27f7cc29e35390eb8` |

To update: `npm pack mermaid@<version>`, unpack, copy `package/dist/mermaid.min.js` and
`package/LICENSE` here, and change the version and hash above and in
`docs-site/tests/test_docs_builds.py`. Trivy does not scan this file (it has no lock file): check
the new version's advisories by hand.
