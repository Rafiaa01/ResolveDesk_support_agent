# Changes from the design document

| Design item | What was built instead | Reason or cost |
|---|---|---|
| Fallback model: Claude Haiku (F7) | Gemini (`gemini-3.5-flash-lite`, free tier) | No paid key needed. Free-tier data may be used by Google, so test data only. |
| DR5: the model may call `get_order` and `list_orders` | Code looks up orders; the model only reads the message and writes answers | Every tool call is controlled by code. Less flexible with unusual requests. |
| Separate support agent role | The manager can also open `GET /support/escalations` (the `agent` role is still accepted) | One staff login is enough for this project. |
| `traces/<id>.json` per conversation | OpenAI Agents SDK tracing, viewed in the OpenAI dashboard | No local trace files. Customer messages are sent to OpenAI traces. |

## Known limit
If OpenAI embeddings fail, retrieval falls back to BM25 keyword search only (lower accuracy, mainly for Roman Urdu).