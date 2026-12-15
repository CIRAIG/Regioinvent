import logging
from types import SimpleNamespace

import pytest

from regioinvent.workflows.regionalization import first_order
from regioinvent.workflows.regionalization import second_order_regionalization


def market(location, name="market for water"):
    return {
        "database": "spatialized",
        "code": location,
        "name": name,
        "reference product": "water",
        "location": location,
        "exchanges": [],
    }


def exchange(provider, amount, kind="technosphere"):
    return {
        "type": kind,
        "name": provider["name"],
        "product": "water",
        "amount": amount,
        "location": provider["location"],
        "database": provider["database"],
        "code": provider["code"],
        "input": (provider["database"], provider["code"]),
    }


@pytest.fixture
def build_mix(monkeypatch):
    # Copy a global market to RoW without loading trade data.
    def load(file):
        return ["water"] if "relevant_non_traded" in file.name else ["RoW"]

    monkeypatch.setattr(first_order, "json", SimpleNamespace(load=load))

    def build(source, *suppliers):
        production = market("GLO", "water production")
        production["code"] = "plant"
        production["exchanges"] = [exchange(production, 1, "production")]
        regio = SimpleNamespace(
            logger=logging.getLogger(__name__),
            eco_to_hs_class={},
            ecoinvent_version="3.12",
            no_inputs_processes=[],
            country_to_ecoinvent_regions={},
            regionalized_ecoinvent_db_name="spatialized",
            target_db_name="trade",
            ei_wurst=[source, production, *suppliers],
            regioinvent_in_wurst=[],
        )
        first_order.first_order_regionalization(regio)
        second_order_regionalization(regio)
        return next(
            ds for ds in regio.regioinvent_in_wurst if ds["name"] == "technology mix for water"
        )

    return build


@pytest.mark.parametrize("amount", [1, -1])
def test_external_supply_is_not_self_consumption(build_mix, amount):
    source, a, b = market("GLO"), market("AA"), market("BB")
    source["exchanges"] = [
        exchange(source, amount, "production"),
        exchange(a, 0.6 * amount),
        exchange(b, 0.4 * amount),
    ]
    mix = build_mix(source, a, b)
    assert mix["exchanges"] == [
        exchange(mix, amount, "production"),
        exchange(a, 0.6 * amount),
        exchange(b, 0.4 * amount),
    ]


@pytest.mark.parametrize("name", ["market for water", "market group for water"])
def test_separate_market_suppliers_and_losses(build_mix, name):
    source = market("GLO", name)
    a = market("AA")
    source["exchanges"] = [
        exchange(source, 1, "production"),
        exchange(a, 1),
        exchange(source, 0.01),
    ]
    mix = build_mix(source, a)
    assert mix["exchanges"] == [
        exchange(mix, 1, "production"),
        exchange(a, 1),
        exchange(mix, 0.01),
    ]
    assert source["exchanges"][-1] == exchange(source, 0.01)


@pytest.mark.parametrize("count", [0, 2])
def test_unresolved_market_supplier(build_mix, count):
    source, supplier = market("GLO"), market("AA")
    source["exchanges"] = [exchange(source, 1, "production"), exchange(supplier, 1)]
    with pytest.raises(ValueError, match="water.*RoW.*AA"):
        build_mix(source, *([supplier] * count))


@pytest.mark.parametrize("share", [0.4, 0.39999999])
def test_no_net_supply(build_mix, share):
    source = market("GLO")
    source["exchanges"] = [
        exchange(source, 1, "production"),
        exchange(source, 0.6),
        exchange(source, share),
    ]
    with pytest.raises(ValueError, match="water.*RoW.*no net supply"):
        build_mix(source)
