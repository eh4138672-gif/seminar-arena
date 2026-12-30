"""The teacher's A2A authentication (HMAC), kept exactly as it was in rivkamos/a2a-agent-arena."""
import hashlib, hmac


def pair_key(token, room, sender):
    """Key that ``sender`` uses towards the owner of ``token``. The owner can recompute it, so no token is ever shared."""
    return hmac.new(token.encode(), f"{room}:{sender}".encode(), hashlib.sha256).hexdigest()
