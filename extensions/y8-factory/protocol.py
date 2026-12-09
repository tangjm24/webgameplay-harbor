"""Shared deterministic initialization for the browser probe and the Harbor runtime."""
def seed_script(seed):
    if type(seed) is not int or not 0 <= seed < 2**32:raise ValueError("Expected uint32 seed")
    return "{let n="+str(seed)+";Math.random=()=>((n=(Math.imul(n,1664525)+1013904223)>>>0)/4294967296);}"
