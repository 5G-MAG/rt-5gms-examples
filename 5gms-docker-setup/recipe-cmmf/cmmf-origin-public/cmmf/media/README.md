# CMMF media root

Place the DASH/HLS content (manifest + segments) in this
directory so the AS containers can pull-ingest it from
`http://cmmf-origin-server:3344/cmmf/media/`.
To serve CMMF-coded content use the [rt-cmmf-encoder](https://github.com/5G-MAG/rt-cmmf-encoder/tree/development) to encode and place the output in this directory.

The CMMF Entry Point template at `../config/vodConfig.json.tmpl` contains a
`<<ADD_YOUR_MPD_PATH_HERE>>` placeholder after `cmmf/media/` in each
`applicationResourceLocators[].locator` entry. Replace it with the path to the
MPD you want to serve, relative to this directory (e.g.
`my_content/dash/manifest.mpd`), using the same path in all three locators.
