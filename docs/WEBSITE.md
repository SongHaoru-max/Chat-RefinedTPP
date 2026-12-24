# Website maintenance

Edit the public homepage in `website/index.html`. Cloudflare Pages reads `wrangler.toml` at the repository root and publishes only `website/`. No frontend build is required for this static site. The local analysis application has a separate frontend.

Preview from the repository root with the following command, then open http://127.0.0.1:8080.

~~~sh
python -m http.server 8080 --bind 127.0.0.1 --directory website
~~~

Test chapter links both with and without HTTP byte-range support. When a same-origin video cannot seek to the chapter, the player loads the complete file for that playback. Closing the dialog cancels that request and releases the temporary URL. Verify the Pages preview and custom domain before merging. Test keyboard focus, captions, both films, chapter offsets and pause on close. Keep the historical MP4 path, #demo and #download. The new #film section links to the v1.0.0 launch film. Both videos use the same origin as the page so that the preview can play chapters independently of the production domain.

Check that no backend, environment, data or source tree is in the deployment output. Inspect actual response bodies if the host returns HTML for missing paths. Offer downloads only after checking the GitHub release assets against their SHA-256 values.
