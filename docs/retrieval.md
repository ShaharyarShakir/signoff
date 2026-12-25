# Documents and retrieval

- Source documents are PDF and DOCX files in `docs_seed/`. Include one table (shipping prices), so parsing is really tested.
- Pipeline: Docling converts to Markdown, LlamaIndex splits by heading, `fastembed` embeds, Neon stores. Keep file name and heading for citations.
- Docling is heavy. Put it in a separate `uv` dependency group, run ingestion on the laptop, use CPU-only PyTorch and never install it on Render. Add any native libraries it needs to the flake.
- Memory: Render's free service is small (check the current limit, about 512 MB). The web and agent libraries plus the embedding runtime measured about 150 MB before loading a model. In step 2, measure peak memory with the model and LlamaIndex loaded. Above 400 MB, stop and propose a hosted embedding API.
