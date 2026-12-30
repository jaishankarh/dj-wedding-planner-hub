"""Read the bootstrap root's HCL and answer IAM questions about its roles.

A small, offline stand-in for AWS policy evaluation, good enough to check the
bootstrap's security promises without an AWS account or OpenTofu providers:

- ``Root.role(name).trusts(sub)``: would this role accept a GitHub OIDC token
  with this subject claim?
- ``Root.role(name).can(action, resource, ctx)``: would this role be allowed
  the action? An explicit Deny wins, then any Allow.

It understands Effect, Action/NotAction, Resource/NotResource and the condition
operators the bootstrap uses. Managed policies are modelled coarsely:
AdministratorAccess allows everything, ReadOnlyAccess allows read verbs.
"""

from __future__ import annotations

import json
import pathlib
import re
from dataclasses import dataclass, field

import hcl2

ACCOUNT_ID = "111122223333"
REGION = "ap-south-1"

_REF = re.compile(r"\$\{([^${}]+)\}")

# What AWS assigns at apply time, at its real length, so a rendered policy is as long as the real one.
ASSIGNED = {
    "<aws_kms_key.state.arn>": f"arn:aws:kms:{REGION}:{ACCOUNT_ID}:key/11111111-2222-3333-4444-555555555555",
    "<aws_iam_openid_connect_provider.github.arn>":
        f"arn:aws:iam::{ACCOUNT_ID}:oidc-provider/token.actions.githubusercontent.com",
    "<aws_route53_zone.wedding.zone_id>": "Z0123456789ABCDEFGHIJ",
    "<aws_s3_bucket.state.arn>": f"arn:aws:s3:::wedding-tofu-state-{ACCOUNT_ID}",
    # The received mail's policies are one per environment (for_each): rendered for the longer name.
    "<each.key>": "production",
    "<aws_s3_bucket.inbound[each.key].arn>": f"arn:aws:s3:::wedding-production-inbound-mail-{ACCOUNT_ID}",
    "<local.inbound_rule_arns[each.key]>":
        f"arn:aws:ses:{REGION}:{ACCOUNT_ID}:receipt-rule-set/wedding-inbound:receipt-rule/wedding-production-inbound",
}


def _unquote(value):
    if isinstance(value, str) and len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def _clean(node):
    """Strip python-hcl2's quoting and block markers."""
    if isinstance(node, dict):
        return {_unquote(k): _clean(v) for k, v in node.items() if k != "__is_block__"}
    if isinstance(node, list):
        return [_clean(v) for v in node]
    return _unquote(node)


class Root:
    """One OpenTofu root directory, parsed, with simple references resolved."""

    def __init__(self, directory: pathlib.Path, variables: dict | None = None):
        """`variables` stands in for a module's inputs (what its caller passes)."""
        self.directory = directory
        self.files = sorted(directory.glob("*.tf"))
        merged: dict[str, list] = {}
        for path in self.files:
            with path.open() as handle:
                for key, blocks in _clean(hcl2.load(handle)).items():
                    merged.setdefault(key, []).extend(blocks)
        self.raw = merged
        self.variables = {}
        for block in merged.get("variable", []):
            for name, body in block.items():
                self.variables[name] = body.get("default")
        self.variables.update(variables or {})
        self.locals = {}
        for block in merged.get("locals", []):
            self.locals.update(block)
        self.resources = self._typed("resource")
        self.data = self._typed("data")

    def _typed(self, kind):
        out: dict[str, dict[str, dict]] = {}
        for block in self.raw.get(kind, []):
            for rtype, named in block.items():
                for name, body in named.items():
                    out.setdefault(rtype, {})[name] = body
        return out

    def resolve(self, value, depth=0):
        """Substitute var.*, local.* and the account id; leave other references as <ref>."""
        if depth > 20:
            raise RecursionError(value)
        if isinstance(value, list):
            return [self.resolve(v, depth + 1) for v in value]
        if isinstance(value, dict):
            return {k: self.resolve(v, depth + 1) for k, v in value.items()}
        if not isinstance(value, str):
            return value
        whole = _REF.fullmatch(value)
        if whole:
            target = self._lookup(whole.group(1).strip())
            if target is not None and not isinstance(target, str):
                return self.resolve(target, depth + 1)

        def substitute(match):
            target = self._lookup(match.group(1).strip())
            if target is None:
                return "<" + match.group(1).strip() + ">"
            return str(self.resolve(target, depth + 1))

        return _REF.sub(substitute, value)

    def _lookup(self, expr):
        if expr.startswith("local."):
            name, *path = expr[len("local."):].split(".")
            value = self.locals.get(name)
            for key in path:
                value = value.get(key) if isinstance(value, dict) else None
            return value
        if expr.startswith("var."):
            return self.variables.get(expr[len("var."):])
        if expr == "data.aws_caller_identity.current.account_id":
            return ACCOUNT_ID
        if expr in ("data.aws_region.current.region", "data.aws_region.current.name"):
            return REGION
        return None

    def _document(self, expr):
        match = re.fullmatch(r"\$\{data\.aws_iam_policy_document\.(\w+)(?:\[each\.key\])?\.json\}", expr)
        if not match:
            raise ValueError(f"policy must reference an aws_iam_policy_document: {expr}")
        body = self.data["aws_iam_policy_document"][match.group(1)]
        statements = []
        for source in body.get("source_policy_documents", []):
            statements.extend(self._document(source))
        statements.extend(Statement.from_hcl(self.resolve(s)) for s in body.get("statement", []))
        for source in body.get("override_policy_documents", []):  # replaces statements by Sid
            overrides = self._document(source)
            sids = {s.sid for s in overrides if s.sid}
            statements = [s for s in statements if s.sid not in sids] + overrides
        return statements

    def rendered(self, name: str) -> str:
        """The minified JSON `data.aws_iam_policy_document.<name>` renders, as IAM will receive it."""
        def one_or_list(values):
            return values[0] if len(values) == 1 else values

        statements = []
        for s in self._document("${data.aws_iam_policy_document." + name + ".json}"):
            out = {"Sid": s.sid} if s.sid else {}
            out["Effect"] = s.effect
            for key, values in (("Action", s.actions), ("NotAction", s.not_actions),
                                ("Resource", s.resources), ("NotResource", s.not_resources)):
                if values:
                    out[key] = one_or_list(values)
            for p in s.principals:
                out.setdefault("Principal", {})[p["type"]] = one_or_list(p["identifiers"])
            if out.get("Principal") == {"*": "*"}:
                out["Principal"] = "*"
            for c in s.conditions:
                out.setdefault("Condition", {}).setdefault(c.test, {})[c.variable] = one_or_list(c.values)
            statements.append(out)
        text = json.dumps({"Version": "2012-10-17", "Statement": statements}, separators=(",", ":"))
        for placeholder, value in ASSIGNED.items():
            text = text.replace(placeholder, value)
        unknown = re.findall(r"<[a-z_]+\.[a-z0-9_.\[\]]+>", text)
        if unknown:
            raise ValueError(f"{name}: give these a realistic value in ASSIGNED: {sorted(set(unknown))}")
        return text

    def role_names(self):
        return [self.resolve(b["name"]) for b in self.resources.get("aws_iam_role", {}).values()]

    def _created(self, resource) -> bool:
        """Whether a resource's `count` makes it. Knows one form: `startswith(var.x, "p") ? 1 : 0`."""
        count = resource.get("count")
        if count is None:
            return True
        match = re.fullmatch(r'\$\{startswith\(var\.(\w+), *"([^"]*)"\) \? 1 : 0\}', str(count))
        if not match:
            raise ValueError(f"teach iam_model this count: {count}")
        return str(self.variables.get(match.group(1))).startswith(match.group(2))

    def role(self, name: str) -> "Role":
        for key, body in self.resources.get("aws_iam_role", {}).items():
            if self.resolve(body["name"]) != name:
                continue
            ref = "${aws_iam_role." + key + "."
            statements, managed = [], []
            for attach in self.resources.get("aws_iam_role_policy_attachment", {}).values():
                if attach["role"].startswith(ref):
                    managed.append(self.resolve(attach["policy_arn"]))
            for inline in self.resources.get("aws_iam_role_policy", {}).values():
                if inline["role"].startswith(ref) and self._created(inline):
                    statements.extend(self._document(inline["policy"]))
            boundary = body.get("permissions_boundary")
            return Role(self._document(body["assume_role_policy"]), Policy(statements, managed),
                        self.resolve(boundary) if boundary else None)
        raise KeyError(f"no aws_iam_role named {name}")

    def policy(self, name: str) -> "Policy":
        for body in self.resources.get("aws_iam_policy", {}).values():
            if self.resolve(body["name"]) == name:
                return Policy(self._document(body["policy"]))
        raise KeyError(f"no aws_iam_policy named {name}")


def _match(pattern: str, value: str, ignore_case=False) -> bool:
    if ignore_case:
        pattern, value = pattern.lower(), value.lower()
    regex = "".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in pattern)
    return re.fullmatch(regex, value, re.DOTALL) is not None


@dataclass
class Condition:
    test: str
    variable: str
    values: list

    def holds(self, context: dict) -> bool:
        test = self.test
        if_exists = test.endswith("IfExists")
        test = test.removesuffix("IfExists")
        quantifier = None
        if ":" in test:
            quantifier, test = test.split(":", 1)
        negate = test.startswith(("StringNot", "ArnNot"))
        if test == "Null":
            absent = self.variable not in context
            return str(absent).lower() in [str(v).lower() for v in self.values]
        if self.variable not in context:
            if if_exists or quantifier == "ForAllValues":
                return True
            return negate
        actual = context[self.variable]
        actual_values = actual if isinstance(actual, list) else [actual]
        if test == "Bool":
            return str(actual).lower() in [str(x).lower() for x in self.values]
        like = test.endswith("Like")

        def one(v):
            return any(_match(p, v) for p in self.values) if like else v in self.values

        hit = all(one(v) for v in actual_values) if quantifier == "ForAllValues" else any(
            one(v) for v in actual_values)
        return not hit if negate else hit


@dataclass
class Statement:
    effect: str
    sid: str = ""
    actions: list = field(default_factory=list)
    not_actions: list = field(default_factory=list)
    resources: list = field(default_factory=list)
    not_resources: list = field(default_factory=list)
    principals: list = field(default_factory=list)
    conditions: list = field(default_factory=list)

    @classmethod
    def from_hcl(cls, s):
        return cls(
            effect=s.get("effect", "Allow"),
            sid=s.get("sid", ""),
            actions=s.get("actions", []),
            not_actions=s.get("not_actions", []),
            resources=s.get("resources", []),
            not_resources=s.get("not_resources", []),
            principals=s.get("principals", []),
            conditions=[Condition(c["test"], c["variable"], c["values"]) for c in s.get("condition", [])],
        )

    def applies(self, action, resource, context) -> bool:
        if self.actions and not any(_match(p, action, True) for p in self.actions):
            return False
        if self.not_actions and any(_match(p, action, True) for p in self.not_actions):
            return False
        if self.resources and not any(_match(p, resource) for p in self.resources):
            return False
        if self.not_resources and any(_match(p, resource) for p in self.not_resources):
            return False
        return all(c.holds(context) for c in self.conditions)


READ_VERBS = ("Get", "List", "Describe", "BatchGet", "Head", "Lookup", "Search", "Select", "View")


class Policy:
    def __init__(self, statements, managed=()):
        self.statements = statements
        self.managed = list(managed)

    def can(self, action: str, resource: str = "*", ctx: dict | None = None) -> bool:
        context = {"aws:RequestedRegion": REGION, **(ctx or {})}
        if any(s.effect == "Deny" and s.applies(action, resource, context) for s in self.statements):
            return False
        if any(s.effect == "Allow" and s.applies(action, resource, context) for s in self.statements):
            return True
        for arn in self.managed:
            if arn.endswith(":policy/AdministratorAccess"):
                return True
            if arn.endswith(":policy/ReadOnlyAccess") and action.split(":", 1)[1].startswith(READ_VERBS):
                return True
        return False


@dataclass
class Role:
    trust: list
    policy: Policy
    permissions_boundary: str | None = None

    def trusts(self, sub: str, aud: str = "sts.amazonaws.com") -> bool:
        context = {
            "token.actions.githubusercontent.com:sub": sub,
            "token.actions.githubusercontent.com:aud": aud,
        }
        for s in self.trust:
            if s.effect != "Allow" or "sts:AssumeRoleWithWebIdentity" not in s.actions:
                continue
            if not any(p.get("type") == "Federated" for p in s.principals) or not s.conditions:
                continue
            if all(c.holds(context) for c in s.conditions):
                return True
        return False

    def can(self, action: str, resource: str = "*", ctx: dict | None = None) -> bool:
        return self.policy.can(action, resource, ctx)
