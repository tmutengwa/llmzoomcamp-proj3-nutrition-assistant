"""Hand-written open-ended questions for LLM-answer evaluation.

Unlike ground_truth.json (single-product retrieval queries), these exercise
the full agent loop: lookup, comparison, constraint filtering, and a
deliberately unanswerable question to check it doesn't hallucinate.
"""

EVAL_QUESTIONS = [
    "Is Chocapic high in sugar?",
    "Which has more fibre, a plain oat cereal or a chocolate cereal?",
    "Find me a snack with less than 5g of sugar per 100g.",
    "What are the ingredients in Alpro oat drink?",
    "Compare the salt content of two different dairy products in the database.",
    "Suggest a high-protein, low-sugar breakfast option.",
    "What's the nutriscore of the most sugary breakfast cereal you can find?",
    "Does the database have any information about a product called 'Zorblax Crunch'?",
]
