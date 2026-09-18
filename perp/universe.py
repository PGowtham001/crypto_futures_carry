"""Point-in-time universe. Built from trailing data only; delisted names included."""
MIN_PERP_ADV = 20e6       # USD, 30d median perp quote volume
MIN_SPOT_ADV = 5e6        # the hedge leg has to be tradeable too
MIN_AGE = 30              # days since listing: new listings have wild, one-way funding


def tag(d):
    d = d.copy()
    d["univ_perp"] = (d["perp_adv"] >= MIN_PERP_ADV) & (d["age"] >= MIN_AGE)
    d["univ_carry"] = d["univ_perp"] & (d["spot_adv"] >= MIN_SPOT_ADV) & d["pair_ok"].eq(True)
    return d
