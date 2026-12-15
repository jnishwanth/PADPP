"""The LLM gateway: the only part of the service that may ask an LLM anything.

Every request goes through `LlmGateway.ask` in gateway.py, which checks, in order: the text is
genuine clean text, the policy allows an LLM for this level, the text holds no order to an AI,
and the finished prompt holds nothing personal. Only then is a provider asked, and its reply is
checked before anything is used.
"""
