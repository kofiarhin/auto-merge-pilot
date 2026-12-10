import math

def classify(value: str) -> str:
    if value in ('one', 'two'):
        return 'valid'
    return 'invalid'

def untested(value):
    if value:
        return 1
    return 0
