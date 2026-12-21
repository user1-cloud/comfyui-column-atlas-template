# Data sources

This site indexes a locally stored archive of ComfyUI columns. Every column keeps its original title, author UID, publish date and source link; titles and prompts are never translated or rewritten.

- A column is included only when at least one image contains a valid ComfyUI workflow prompt.
- Images without workflows stay visible with the column, but they never produce prompt entries or model usage.
- Raw workflow JSON, original image files and local paths are not published. Only allow-listed fields, thumbnails and preview images are exported.

# How data is updated

Data is generated entirely on the maintainer's machine from the local archive. The updater does not rely on online APIs, cookies, or cloud fetching. After each update, data is validated against the JSON Schema, checked for referential integrity and scanned for privacy leaks before the static site is built locally and the generated data is committed. GitHub Actions in the site repository only validate and deploy the site.

Local model scan results come only from the maintainer's machine and are never overwritten as “missing” in CI. Newly seen models remain “not checked” until a local scan runs.

# Attribution and corrections

All images and columns remain the property of their original authors. This site only organizes archived information and links back to the source; no additional license is claimed.

To request a correction or removal, contact the maintainer through the repository issue tracker or the original column recorded in the archive. Please include the source link and a short explanation.

# Privacy

This site does not collect visitor personal data and has no backend service or runtime database. It is fully static; search and filtering run entirely in the browser.