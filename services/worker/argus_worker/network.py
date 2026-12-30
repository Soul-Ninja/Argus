"""Decide which addresses may be contacted for a website that someone else runs."""

import ipaddress

import dns.exception
import dns.resolver

# Ranges that can carry a private IPv4 address inside a public-looking IPv6 one.
TUNNELS = [ipaddress.ip_network(n) for n in ("2001::/23", "2002::/16")]
GLOBAL_IPV6 = ipaddress.ip_network("2000::/3")


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast:
        return False
    return ip.version == 4 or (ip in GLOBAL_IPV6 and not any(ip in tunnel for tunnel in TUNNELS))


def resolver() -> dns.resolver.Resolver:
    return dns.resolver.Resolver()


def public_addresses(host: str, seconds: float) -> list[str]:
    """Every address of a host, or none if any of them is private. Connect only to these."""
    addresses: list[str] = []
    for kind in ("A", "AAAA"):
        try:
            answer = resolver().resolve(f"{host}.", kind, lifetime=seconds, search=False)
            addresses += [record.address for record in answer]
        except dns.exception.DNSException:
            continue
    return addresses if all(is_public(address) for address in addresses) else []
