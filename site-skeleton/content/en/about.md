## Data sources

This site indexes columns from the maintainer's own Bilibili account and locally curated records. Every column keeps its original title, author UID, publish date and source link; titles and prompts are never translated or rewritten.

- Each column can contain any number of body images; prompts, LoRA usage and base models come from the maintainer's local parser run or manual entries.
- When an image has no data for a field, the page simply leaves it empty.
- Raw workflow JSON, original image files and local paths are not published. Only curated fields and a single sanitized preview image per picture are exported.

## How data is updated

Everything is produced on the maintainer's machine: columns and images are collected first, image metadata is parsed into the column database, and `atlas publish` derives indexes, preview images and the static site. GitHub Actions in this repository only validate and deploy.

## Attribution and corrections

All images and columns remain the property of their original authors. This site only organizes public information and links back to the source; no additional license is claimed.

To request a correction or removal, contact the maintainer through the repository issue tracker or the original column. Please include the source link and a short explanation.

## Privacy

This site does not collect visitor personal data and has no backend service or runtime database. It is fully static; search and filtering run entirely in the browser.