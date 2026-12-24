"""Stdio entry point for clients that launch the server by absolute path."""
from backend.pubmed_mcp import server
from backend.settings import load_local_settings

if __name__ == "__main__":
    load_local_settings()
    server().run(transport="stdio")
