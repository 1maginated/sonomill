- Hosted AI (Gemini and others): the playlist box, the Ask box and the cover checks work again. They sent a setting Google
  refuses, and the second try let the model think until it had no room left to answer.
- Hosted AI: when a hosted service is busy, the next service in your order answers that request, and the busy one is
  asked again for the next. A cover that got no answer from any of them is checked on the next run instead of being
  marked unsure.
- Settings > AI models: Test now also asks the model a very short question, so a model the service lists but no longer
  answers with is found there. The suggested model is `gemini-3.5-flash-lite`: Google closed the 2.5 models to accounts
  that never used them.
