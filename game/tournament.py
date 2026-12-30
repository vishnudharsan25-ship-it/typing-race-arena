from math import ceil


def split_groups(players, group_size=5, allow_singletons=False):
    players = list(players)
    if len(players) < (1 if allow_singletons else 2):
        raise ValueError("At least two registered players are required.")
    size = max(1 if allow_singletons else 2, min(int(group_size), 10))
    # Distribute evenly so the final group is not a singleton.
    count = ceil(len(players) / size)
    base, extra = divmod(len(players), count)
    groups, offset = [], 0
    for index in range(count):
        length = base + (1 if index < extra else 0)
        groups.append(players[offset:offset + length])
        offset += length
    return groups


def qualify(results, count):
    from game.ranking import rank_results
    return rank_results(results)[:max(0, int(count))]
