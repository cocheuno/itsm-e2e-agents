"""The CI service is the relationship walk, then the catalog service of that CI."""

from e2e.evidence import service_of


def test_application_with_no_parent_uses_its_catalog_service() -> None:
    parents = {"syn-prd-lx-001": ["syn-store-checkout"]}
    catalog = {"syn-store-checkout": "SYN Online Store", "syn-prd-lx-001": "SYN Online Store"}
    assert (
        service_of("syn-store-checkout", parents, catalog, {"SYN Online Store"})
        == "SYN Online Store"
    )


def test_a_reached_service_ci_is_the_service() -> None:
    parents = {"syn-store-checkout": ["SYN Online Store"]}
    catalog = {"syn-store-checkout": "SYN Store DevOps"}
    assert (
        service_of("syn-store-checkout", parents, catalog, {"SYN Online Store"})
        == "SYN Online Store"
    )


def test_two_reached_service_cis_leave_the_service_empty() -> None:
    parents = {"syn-net-sw-01": ["SYN Online Store", "SYN Payments"]}
    assert service_of("syn-net-sw-01", parents, {}, {"SYN Online Store", "SYN Payments"}) == ""
