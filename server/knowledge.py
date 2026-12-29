"""Read-only LangChain tool for the workspace guide search."""

from langchain.tools import tool
from langsmith import tracing_context

from .database import Database
from .models import KnowledgeQuery
from .retrieval import retrieve


def guide_search(database: Database):
    # Capture the server's connection target outside the model-facing input schema.
    @tool(args_schema=KnowledgeQuery)
    def search_guides(question: str, product: str | None = None) -> dict:
        """Find cited warranty clauses and assembly steps, optionally restricted to one SKU."""
        sources, method = retrieve(question, product, database=database)
        return {"method": method, "sources": sources[:4]}

    def search(query: KnowledgeQuery) -> dict:
        with tracing_context(enabled=False):
            return search_guides.invoke(query.model_dump())

    return search
