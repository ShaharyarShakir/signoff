# Documents and retrieval

- Source documents are PDF and DOCX files in `docs_seed/`. Include one table (shipping prices), so parsing is really tested.
- Pipeline: Docling converts to Markdown, LlamaIndex splits by heading, Cloudflare Workers AI embeds, Neon stores. Keep file name and heading for citations.
- Docling is heavy. Put it in a separate `uv` dependency group, run ingestion on the laptop, use CPU-only PyTorch and never install it on Render. Add any native libraries it needs to the flake.
- Memory: Render's free service is small (check the current limit, about 512 MB). Keep the server's peak under 400 MB, and measure it again after adding a heavy library. This is why embeddings are hosted: a local model took it over the limit.
