# Behaviour

- Answer policy questions only from retrieved documents, and show the source. If they don't cover it, say so.
- `lookup_order(order_id, email)`: both must match. Never reveal another customer's order.
- `request_refund(order_id, email, reason)`: only creates a pending request. LangGraph pauses with `interrupt()` and saves state with the Postgres checkpointer.
- **Code, not the model, enforces refund rules:** delivered, within 30 days, not a sale item, not already refunded. (Damaged-item claims are out of scope for v1.)
- Approving or rejecting resumes the graph. A second approval of the same request does nothing.
- The demo has an approval panel clearly labelled as the staff view. A visitor can only approve requests from their own session.
- Rate limit the chat endpoint and cap tokens per reply. CORS allows only the frontend origin.
