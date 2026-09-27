# Insurellm RAG

A Retrieval-Augmented Generation (RAG) system built on a fictional company's ("Insurellm") internal knowledge base. The project explores RAG fundamentals through two implementations of increasing sophistication, plus a dedicated evaluation suite for measuring retrieval and answer quality.

## Overview

The knowledge base consists of markdown documents (company info, employees, products, contracts) organized by type. Documents are chunked, embedded, and stored in a vector database, then retrieved at query time to ground LLM-generated answers.

Two implementations are included:

| | `implementation/` | `pro_implementation/` |
|---|---|---|
| Chunking | Fixed-size, recursive character splitting | LLM-generated chunks (headline + summary + original text) |
| Embeddings | HuggingFace `all-MiniLM-L6-v2` | OpenAI `text-embedding-3-large` |
| Vector store | Chroma (via LangChain) | Chroma (direct client) |
| Retrieval | Single-pass similarity search | Query rewriting + dual retrieval + LLM re-ranking |
| Frameworks | LangChain | OpenAI SDK, LiteLLM |

## Project structure

```
implementation/       Baseline RAG pipeline (LangChain + Chroma)
  ingest.py            Load, chunk, and embed the knowledge base
  answer.py            Retrieve context and answer questions

pro_implementation/   Advanced RAG pipeline
  ingest.py            LLM-based chunking and embedding
  answer.py            Query rewriting, dual retrieval, and re-ranking

evaluation/           Evaluation suite for the pro implementation
  test.py              Test question schema and loader
  eval.py              Retrieval metrics (MRR, nDCG, keyword coverage)
                       and LLM-as-judge answer scoring (accuracy,
                       completeness, relevance)
  tests.jsonl          Test questions with expected keywords and
                       reference answers

evaluator.py           Gradio dashboard for running evaluations

starting_0*.ipynb      Exploratory notebooks tracing the build-up from
                       chunking and embeddings to advanced retrieval
```

## Setup

```bash
git clone https://github.com/johankarkaria/Insurellm_RAG.git
cd Insurellm_RAG
uv sync   # or: pip install -r requirements.txt
```

Create a `.env` file with the required API keys (`OPENAI_API_KEY`, and any others used by the models you select).

Place your knowledge base under `knowledge-base/`, with one subfolder per document type (e.g. `company/`, `employees/`, `products/`, `contracts/`), each containing `.md` files.

## Usage

**Build the vector store**
```bash
python -m implementation.ingest        # baseline
python -m pro_implementation.ingest    # advanced (LLM-based chunking)
```

**Ask a question**
```python
from pro_implementation.answer import answer_question

response, sources = answer_question("Who founded Insurellm?")
```

**Run evaluations**
```bash
python -m evaluation.eval <test_row_number>   # single test, CLI
python evaluator.py                            # full suite, Gradio dashboard
```

## Evaluation metrics

- **Retrieval:** Mean Reciprocal Rank (MRR), normalized DCG, and keyword coverage against a set of labeled test questions in `evaluation/tests.jsonl`.
- **Answer quality:** LLM-as-a-judge scoring on accuracy, completeness, and relevance against reference answers.

## Tech stack

Python · LangChain · OpenAI API · HuggingFace Transformers · Chroma · LiteLLM · Gradio · Pydantic