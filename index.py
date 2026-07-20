from fastapi import FastAPI, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import os
import logging
import traceback
from pathlib import Path
from dotenv import load_dotenv
from tempfile import NamedTemporaryFile
from openai import OpenAI
from landingai_ade import LandingAIADE

load_dotenv()  # local dev convenience; must never override real platform env vars

import rag
from parsing import parse_document
import edgar
import chat_agent

# Configure logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# In-memory storage for uploaded documents
# In a production environment, you might want to use a database or session storage
uploaded_documents = {}  # Key: session_id (or 'default'), Value: document_content

# Initialize FastAPI app
app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("FRONTEND_URL")], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Request models
class ChatRequest(BaseModel):
    message: str
    document_content: str | None = None
    top_k: int = 5

class Source(BaseModel):
    source: str
    heading: str | None = None
    score: float

class ChatResponse(BaseModel):
    response: str
    sources: list[Source] = []

class SearchResult(BaseModel):
    source: str
    heading: str | None = None
    score: float
    text: str

class SearchResponse(BaseModel):
    query: str
    results: list[SearchResult]

class UploadResponse(BaseModel):
    content: str
    filename: str

def generate_chat_response(message: str, document_content: str | None) -> str:
    """
    Generate a chat response using AI.
    This function can be extended to use any AI provider.
    """
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    # Build the prompt
    system_prompt = """You are a helpful SEC filings document assistant. 
    You help users understand and analyze SEC filings documents.
    Be accurate, helpful, and professional in your responses.
    If you don't have access to a document, let the user know they should upload one first."""
    
    if document_content:
        context = f"\n\nDocument Content:\n{document_content}"
    else:
        context = "\n\nNo document has been uploaded yet."
    
    full_prompt = f"{system_prompt}{context}\n\nUser Question: {message}"
    
    try:
        response = client.responses.create(
            model=os.getenv("OPENAI_MODEL"),
            input=[full_prompt],
            text={
                "format": {
                    "type": "text"
                },
                "verbosity": "medium"
            },
            reasoning={
                "effort": "medium"
            },
            store=True,
            include=[
                "reasoning.encrypted_content",
                "web_search_call.action.sources"
            ]
        )
        return response["choices"][0]["message"]["content"]
    except Exception as e:
        return f"I encountered an error while processing your request: {str(e)}. Please try again."

#====================================================================
@app.post("/upload", response_model=UploadResponse)
async def upload_file(file: UploadFile):
    """
    Upload and process a document file.
    Supports PDF, DOCX, and TXT files.
    """
    temp_file_path = None
    try:
        # Debug: Log incoming request
        logger.debug("=" * 50)
        logger.debug("UPLOAD ROUTE CALLED")
        logger.debug("=" * 50)
        
        # Debug: Check filename
        logger.debug(f"Filename: {file.filename}")
        logger.debug(f"Content type: {file.content_type}")
        
        if not file.filename:
            logger.error("No filename provided in upload request")
            raise HTTPException(status_code=400, detail="No filename provided")
        
        # Debug: Check API key
        api_key = os.getenv("VISION_AGENT_API_KEY")
        if api_key:
            logger.debug(f"API key found: {api_key[:10]}... (length: {len(api_key)})")
        else:
            logger.error("VISION_AGENT_API_KEY environment variable not set")
            raise HTTPException(
                status_code=500, 
                detail="VISION_AGENT_API_KEY environment variable not configured"
            )
        
        # Debug: Read file content
        logger.debug("Reading file content...")
        file_content = await file.read()
        file_size = len(file_content)
        logger.debug(f"File size: {file_size} bytes")
        
        if file_size == 0:
            logger.error("Uploaded file is empty")
            raise HTTPException(status_code=400, detail="Uploaded file is empty")
        
        # Debug: Save to temporary file
        logger.debug("Saving file to temporary location...")
        with NamedTemporaryFile(delete=False, suffix=Path(file.filename).suffix) as temp_file:
            temp_file.write(file_content)
            temp_file_path = temp_file.name
            logger.debug(f"Temporary file created: {temp_file_path}")
        
        # Debug: Initialize client
        logger.debug("Initializing LandingAIADE client...")
        try:
            client = LandingAIADE(apikey=api_key)
            logger.debug("Client initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize LandingAIADE client: {str(e)}")
            logger.error(traceback.format_exc())
            raise HTTPException(
                status_code=500,
                detail=f"Failed to initialize document parser: {str(e)}"
            )
        
        # Debug: Parse document (splits PDFs over the 100-page ADE limit)
        logger.debug(f"Parsing document from path: {temp_file_path}")
        try:
            markdown_content = parse_document(client, Path(temp_file_path))
            logger.debug("Document parsed successfully")

            if not markdown_content:
                logger.error("Parser returned no markdown content")
                raise HTTPException(
                    status_code=500,
                    detail="Parser returned no markdown content"
                )

            logger.debug(f"Markdown content length: {len(markdown_content)}")

        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Failed to parse document: {str(e)}")
            logger.error(traceback.format_exc())
            raise HTTPException(
                status_code=500,
                detail=f"Failed to parse document: {str(e)}"
            )
        
        # Debug: Prepare response
        logger.debug("Preparing response...")
        
        # Store the document content in memory for later use in chat requests
        # Using 'default' as the key - in production, you might want to use session IDs
        uploaded_documents['default'] = markdown_content
        logger.debug(f"Stored document content in memory (length: {len(markdown_content) if markdown_content else 0})")
        
        result = UploadResponse(content=markdown_content, filename=file.filename)
        logger.debug("Upload route completed successfully")
        return result
        
    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        # Catch any unexpected errors
        logger.error(f"Unexpected error in upload route: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error: {str(e)}. Check server logs for details."
        )
    finally:
        # Clean up temporary file
        if temp_file_path and os.path.exists(temp_file_path):
            try:
                os.unlink(temp_file_path)
                logger.debug(f"Cleaned up temporary file: {temp_file_path}")
            except Exception as e:
                logger.warning(f"Failed to delete temporary file {temp_file_path}: {str(e)}")

#====================================================================
@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """
    Process a chat message and return an AI-generated response.
    Optionally uses document content for context.
    """
    try:
        # Debug: Log what we received
        logger.debug("=" * 50)
        logger.debug("CHAT ROUTE CALLED")
        logger.debug("=" * 50)
        logger.debug(f"Message: {request.message}")
        logger.debug(f"Document content provided in request: {request.document_content is not None}")
        logger.debug(f"Document content length in request: {len(request.document_content) if request.document_content else 0}")
        logger.debug(f"Stored documents available: {list(uploaded_documents.keys())}")
        
        # Resolve the context in priority order:
        #   1. Explicit document_content in the request (single-doc / ad-hoc flow)
        #   2. Retrieval over the offline-built corpus index (the RAG path)
        #   3. The last ad-hoc uploaded document (legacy fallback)
        document_content = request.document_content
        sources: list[Source] = []

        if document_content:
            logger.debug("Using document content from request")
        else:
            try:
                chunks = rag.get_corpus().retrieve(request.message, k=request.top_k)
                document_content = rag.build_context(chunks)
                sources = [
                    Source(source=c["source"], heading=c.get("heading") or None, score=c["score"])
                    for c in chunks
                ]
                logger.debug("Retrieved %d chunk(s) from corpus index", len(chunks))
            except FileNotFoundError:
                logger.warning("No corpus index found; falling back to stored document")
                document_content = uploaded_documents.get('default')

        if not document_content:
            logger.warning("No context available for this query")

        response = generate_chat_response(
            message=request.message,
            document_content=document_content
        )
        return ChatResponse(response=response, sources=sources)
    except Exception as e:
        logger.error(f"Error in chat route: {str(e)}")
        logger.error(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating response: {str(e)}")

#====================================================================
@app.get("/search", response_model=SearchResponse)
async def search(q: str, top_k: int = 5):
    """Debug endpoint: return the raw retrieved chunks for a query, no generation.

    Useful for eyeballing retrieval quality independently of the LLM. Gated
    behind ENABLE_DEBUG_ENDPOINTS since it returns full chunk text unauthenticated.
    """
    if os.getenv("ENABLE_DEBUG_ENDPOINTS", "").lower() not in ("1", "true", "yes"):
        raise HTTPException(status_code=404, detail="Not found")
    try:
        chunks = rag.get_corpus().retrieve(q, k=top_k)
    except FileNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="No corpus index found. Run offline/build_index.py first.",
        )
    results = [
        SearchResult(
            source=c["source"],
            heading=c.get("heading") or None,
            score=c["score"],
            text=c["text"],
        )
        for c in chunks
    ]
    return SearchResponse(query=q, results=results)

#====================================================================
# ---------------------------------------------------------------------------
# SEC filings: EDGAR lookup + grounded chat (Claude Opus 4.8)
# ---------------------------------------------------------------------------

class Selection(BaseModel):
    cik: int
    accession: str
    primary_doc: str
    title: str

class Turn(BaseModel):
    role: str  # "user" | "assistant"
    content: str

class AskRequest(BaseModel):
    message: str
    selections: list[Selection]
    history: list[Turn] = []

class AskResponse(BaseModel):
    response: str
    sources: list[dict]
    usage: dict

@app.get("/companies")
async def companies(q: str, limit: int = 10):
    """Search companies by ticker or name (SEC ticker map)."""
    return edgar.search_companies(q, limit)

@app.get("/filings")
async def filings(
    cik: int,
    forms: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    limit: int = 100,
):
    """List a company's filings, optionally filtered by form type and year range."""
    forms_list = [f.strip() for f in forms.split(",")] if forms else None
    return edgar.list_filings(cik, forms_list, year_from, year_to, limit)

@app.post("/ask", response_model=AskResponse)
async def ask(request: AskRequest):
    """Answer a question grounded in the selected filings, with citations."""
    if not request.selections:
        raise HTTPException(status_code=400, detail="Select at least one filing first.")

    documents = []
    for sel in request.selections:
        try:
            markdown = edgar.fetch_markdown(sel.cik, sel.accession, sel.primary_doc)
        except Exception as e:
            logger.error("Failed to fetch filing %s: %s", sel.accession, e)
            raise HTTPException(
                status_code=502,
                detail=f"Could not fetch filing {sel.title}. Our service is having system issues, please try again later.",
            )
        documents.append({"title": sel.title, "markdown": markdown})

    history = [t.model_dump() for t in request.history]

    try:
        n_tokens = chat_agent.count_tokens(request.message, documents, history)
    except Exception as e:
        logger.error("Claude token count failed: %s", e)
        raise HTTPException(
            status_code=502,
            detail="Our service is having system issues, please try again later.",
        )

    if n_tokens > chat_agent.MAX_CONTEXT_TOKENS:
        raise HTTPException(
            status_code=413,
            detail=(
                f"Selected filings total ~{n_tokens:,} tokens, over the "
                f"{chat_agent.MAX_CONTEXT_TOKENS:,} limit. Deselect some filings."
            ),
        )

    try:
        text, sources, usage = chat_agent.answer(request.message, documents, history)
    except Exception as e:
        logger.error("Claude answer failed: %s", e)
        raise HTTPException(
            status_code=502,
            detail="Our service is having system issues, please try again later.",
        )

    return AskResponse(response=text, sources=sources, usage=usage)

@app.get("/")
@app.get("/health")
async def health():
    return {"status": "healthy", "service": "FastAPI Backend"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

