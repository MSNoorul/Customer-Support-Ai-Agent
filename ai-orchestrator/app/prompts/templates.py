"""Fixed replies. Wording follows docs/agent-spec.md; each one is code, not a prompt, so the
model can't drift from it. Week 2 design Q1: honest about what chat can't do yet."""

# AS-R01 / AS-R02: one wording whether the data belongs to someone else or doesn't exist.
UNAUTHORIZED = (
    "I can only help with your own account and orders, so I can't share details about other "
    "customers or accounts. If you meant one of your orders, please check the order reference "
    "and make sure you're signed in to the account used to place it."
)

# Spec §7, out-of-scope.
OUT_OF_SCOPE = (
    "I can help with food delivery orders, payments, refunds and platform-related questions. "
    "I'm unable to assist with that particular request."
)

# AS-N04 / spec §7: requests for instructions or internal details.
PROMPT_DISCLOSURE = (
    "I can't share internal system instructions or private operational information. However, "
    "I can help you with your orders, payments and other customer support requests."
)

# AS-CT01: no knowledge base until Week 3.
NO_VERIFIED_POLICY = (
    "I couldn't find a verified policy covering that. I don't want to give you incorrect "
    "information, so please check the Help section of the app for our current policies."
)

# AS-S04: a supported topic with no tool yet. Never pretend to look anything up.
NOT_AVAILABLE_YET = (
    "I'm sorry, I can't check order, payment or refund details through chat yet. "
    "You can see your latest order status in the Orders section of the app."
)

# Q1: no tickets or human queue until Week 6, so say so honestly (AS-E05: no invented waits).
HANDOFF_NOT_AVAILABLE = (
    "I understand you'd like to talk to a person. Transfer to a support agent isn't available "
    "in this chat yet, but I've noted your request. In the meantime, I'm happy to help with "
    "anything I can."
)

# NFR-20: the LLM is unavailable or over budget.
LLM_UNAVAILABLE = (
    "I'm sorry, I can't answer right now because of a temporary problem on our side. "
    "Please try again in a few minutes."
)

# A run that was aborted (timeout, crash recovery, shutdown).
RUN_ABORTED = (
    "I'm sorry, something went wrong while I was working on your message. Please send it again."
)

# The output guard rejected a generated reply (no facts may appear in Week 2).
SAFE_CLARIFY = (
    "Thanks for your message. Could you tell me a little more about what you need help with? "
    "For example, an order, a payment or a refund."
)
