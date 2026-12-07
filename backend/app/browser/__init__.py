"""Browser companion bridge: what the Aya Chrome extension may ask the local backend for.

The extension fills application forms in the user's own browser. It never calls a model here: field
mapping is deterministic in the extension, and this package only hands out profile values, CV bytes
and records an audit trail. Every endpoint requires the pairing token (see ``pairing``).
"""
