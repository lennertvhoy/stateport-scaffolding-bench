"""Hidden grader for Lab 01: IPv4 Subnet Membership and Usable Host Counter."""

from __future__ import annotations

import pytest

from subnet_check import is_in_subnet, usable_host_count


def test_standard_subnet_membership():
    assert is_in_subnet("192.168.10.42", "192.168.10.0/24") is True
    assert is_in_subnet("192.168.11.1", "192.168.10.0/24") is False


def test_network_and_broadcast_boundaries():
    assert is_in_subnet("10.0.4.0", "10.0.4.0/22") is True
    assert is_in_subnet("10.0.7.255", "10.0.4.0/22") is True
    assert is_in_subnet("10.0.8.0", "10.0.4.0/22") is False


def test_non_strict_cidr_host_bits_accepted():
    assert is_in_subnet("172.16.5.200", "172.16.5.12/24") is True


def test_usable_host_counts_standard_and_edge_prefixes():
    assert usable_host_count("192.168.1.0/24") == 254
    assert usable_host_count("10.0.0.0/30") == 2
    assert usable_host_count("10.0.0.0/31") == 2
    assert usable_host_count("10.0.0.1/32") == 1


def test_invalid_inputs_and_ipv6_rejected():
    with pytest.raises(ValueError):
        is_in_subnet("999.1.1.1", "10.0.0.0/8")
    with pytest.raises(ValueError):
        is_in_subnet("10.0.0.1", "10.0.0.1")
    with pytest.raises(ValueError):
        is_in_subnet("2001:db8::1", "2001:db8::/32")
    with pytest.raises(ValueError):
        usable_host_count("not-a-cidr")
