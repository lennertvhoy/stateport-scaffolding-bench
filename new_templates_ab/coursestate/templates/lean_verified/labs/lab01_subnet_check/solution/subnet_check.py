"""Reference solution for Lab 01: IPv4 Subnet Membership and Usable Host Counter."""

from __future__ import annotations

import ipaddress


def _parse_ipv4_network(cidr_str: str) -> ipaddress.IPv4Network:
    if not isinstance(cidr_str, str) or "/" not in cidr_str:
        raise ValueError(f"Expected IPv4 CIDR string with prefix length: {cidr_str!r}")
    return ipaddress.IPv4Network(cidr_str.strip(), strict=False)


def is_in_subnet(ip_str: str, cidr_str: str) -> bool:
    """Return True if IPv4 address `ip_str` belongs to IPv4 network `cidr_str`."""
    if not isinstance(ip_str, str):
        raise ValueError(f"Expected IPv4 address string: {ip_str!r}")
    addr = ipaddress.IPv4Address(ip_str.strip())
    net = _parse_ipv4_network(cidr_str)
    return addr in net


def usable_host_count(cidr_str: str) -> int:
    """Return usable host count for an IPv4 CIDR block (handling /31 and /32)."""
    net = _parse_ipv4_network(cidr_str)
    if net.prefixlen == 32:
        return 1
    if net.prefixlen == 31:
        return 2
    return net.num_addresses - 2
