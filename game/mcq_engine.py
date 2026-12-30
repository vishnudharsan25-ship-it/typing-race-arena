import random

# Coding MCQ bank: (topic, question, options, answer_index)
MCQ_BANK = [
    ("Python", "What does len([10, 20, 30]) return in Python?", ["2", "3", "4", "Error"], 1),
    ("Python", "Which keyword defines a function in Python?", ["fun", "def", "lambda only", "define"], 1),
    ("Python", "What is the output of print(2 + 3 * 2)?", ["10", "8", "12", "6"], 1),
    ("Python", "Which value is boolean in Python?", ["yes", "1", "True", "TRUE"], 2),
    ("Python", "What does list.append(x) do?", ["Removes x", "Adds x at the end", "Sorts the list", "Copies the list"], 1),
    ("Python", "Which starts a comment in Python?", ["//", "#", "<!--", "--"], 1),
    ("JavaScript", "Which keyword declares a constant in JavaScript?", ["var", "let", "const", "constant"], 2),
    ("JavaScript", "What does === check in JavaScript?", ["Value only", "Value and type", "Assignment", "String length"], 1),
    ("JavaScript", "Which method adds an element to the end of an array?", ["push()", "pop()", "add()", "insert()"], 0),
    ("JavaScript", "What is typeof null in JavaScript?", ["\"null\"", "\"undefined\"", "\"object\"", "\"number\""], 2),
    ("HTML", "Which tag creates a hyperlink in HTML?", ["<link>", "<a>", "<href>", "<url>"], 1),
    ("HTML", "Which tag defines the largest heading?", ["<head>", "<h6>", "<heading>", "<h1>"], 3),
    ("CSS", "Which property changes text colour in CSS?", ["font-style", "color", "text-colour", "background"], 1),
    ("CSS", "Which selector targets an element with id=\"app\"?", [".app", "#app", "app", "*app"], 1),
    ("SQL", "Which SQL keyword retrieves data from a table?", ["GET", "FETCH ALL", "SELECT", "OPEN"], 2),
    ("SQL", "Which clause filters rows in SQL?", ["WHERE", "IF", "FILTER", "HAVING only"], 0),
    ("Logic", "What is 5 % 2 in most programming languages?", ["2.5", "1", "0", "3"], 1),
    ("Logic", "Which operator is logical AND?", ["+", "&&", "&|", "and&"], 1),
    ("Logic", "After i++, what happens to i?", ["It resets to 0", "It decreases by 1", "It increases by 1", "It becomes null"], 2),
    ("General", "What does CPU stand for?", ["Central Processing Unit", "Computer Personal Unit", "Central Program Utility", "Core Processing Utility"], 0),
    ("General", "Which is NOT a programming language?", ["Python", "JavaScript", "HTML", "C++"], 2),
    ("General", "Binary of decimal 5 is:", ["101", "110", "100", "111"], 0),
    ("Web", "What does fetch() return in JavaScript?", ["A string", "A Promise", "An integer", "A boolean"], 1),
    ("Web", "JSON.parse('{\"a\":1}') returns:", ["A string", "An object", "An error always", "A number"], 1),
    ("Python", "range(3) produces:", ["0,1,2,3", "1,2,3", "0,1,2", "3,2,1"], 2),
    ("Python", "Which is a mutable type in Python?", ["tuple", "str", "list", "int"], 2),
]

DEFAULT_MCQ_COUNT = 5


def mcq_milestones(total_tokens=40, mcq_count=DEFAULT_MCQ_COUNT):
    """Typing-progress checkpoints (count of submitted tokens) where an MCQ gates the race."""
    if mcq_count <= 0:
        return []
    step = total_tokens / (mcq_count + 1)
    return [max(1, min(total_tokens - 1, round(step * (i + 1)))) for i in range(mcq_count)]


def make_mcqs(count=DEFAULT_MCQ_COUNT, seed=None):
    """Deterministically pick MCQs and shuffle options per seed. Answer index is recomputed."""
    rng = random.Random(seed)
    picked = rng.sample(MCQ_BANK, k=min(count, len(MCQ_BANK)))
    mcqs = []
    for topic, question, options, answer in picked:
        opts = list(options)
        correct_text = opts[answer]
        rng.shuffle(opts)
        mcqs.append({
            "topic": topic,
            "question": question,
            "options": opts,
            "answer_index": opts.index(correct_text),
        })
    return mcqs


def public_mcq(mcq):
    """Strip the answer before sending an MCQ to a client."""
    if not mcq:
        return None
    return {"topic": mcq.get("topic", "Coding"), "question": mcq.get("question", ""), "options": list(mcq.get("options", []))}


def pending_mcq_index(current_index, mcq_current_index, mcqs, total_tokens):
    """Return the MCQ index that is currently gating the player, or None."""
    if not mcqs or mcq_current_index >= len(mcqs):
        return None
    milestones = mcq_milestones(total_tokens, len(mcqs))
    if mcq_current_index < len(milestones) and current_index >= milestones[mcq_current_index]:
        return mcq_current_index
    return None
