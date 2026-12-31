"""The AI note-labelling contract: requests, hand-label sheets, saved-output validation and agreement.

Nothing here calls a model. `python -m formosa.ai prepare` writes the request files (team tool);
`python -m formosa.ai validate FILE` checks one saved output file; the notes stage reads saved outputs only.
"""
