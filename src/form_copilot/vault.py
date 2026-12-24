import argparse
import json
import os
from pathlib import Path
from cryptography.fernet import Fernet
import keyring

SERVICE_NAME = "form-copilot-vault"
ACCOUNT_NAME = "default-profile-key"
DEFAULT_VAULT = Path("profiles/vault.enc")
DEFAULT_DRAFT = Path("profiles/my_profile.json")
EXAMPLE_PROFILE = Path("config/profile.example.json")


def _get_or_create_key() -> bytes:
  key = keyring.get_password(SERVICE_NAME, ACCOUNT_NAME)
  if key:
    return key.encode("utf-8")
  generated = Fernet.generate_key()
  keyring.set_password(SERVICE_NAME, ACCOUNT_NAME, generated.decode("utf-8"))
  return generated


def _deep_merge(base: dict, override: dict) -> dict:
  result = dict(base)
  for k, v in override.items():
    if isinstance(v, dict) and isinstance(result.get(k), dict):
      result[k] = _deep_merge(result[k], v)
    else:
      result[k] = v
  return result


def save_encrypted_profile(
    profile_path: Path, vault_path: Path = DEFAULT_VAULT
) -> None:
  text = profile_path.read_text(encoding="utf-8-sig")
  parsed = json.loads(text)
  if EXAMPLE_PROFILE.exists():
    template = json.loads(EXAMPLE_PROFILE.read_text(encoding="utf-8-sig"))
    parsed = _deep_merge(template, parsed)
  clean_bytes = json.dumps(parsed, indent=2, ensure_ascii=False).encode(
      "utf-8"
  )
  fernet = Fernet(_get_or_create_key())
  vault_path.parent.mkdir(parents=True, exist_ok=True)
  vault_path.write_bytes(fernet.encrypt(clean_bytes))


def load_encrypted_profile(vault_path: Path = DEFAULT_VAULT) -> dict:
  fernet = Fernet(_get_or_create_key())
  decrypted = fernet.decrypt(vault_path.read_bytes())
  data = json.loads(decrypted.decode("utf-8-sig"))
  if EXAMPLE_PROFILE.exists():
    template = json.loads(EXAMPLE_PROFILE.read_text(encoding="utf-8-sig"))
    return _deep_merge(template, data)
  return data


def edit_vault(
    vault_path: Path = DEFAULT_VAULT, draft_path: Path = DEFAULT_DRAFT
) -> None:
  draft_path.parent.mkdir(parents=True, exist_ok=True)
  if vault_path.exists():
    data = load_encrypted_profile(vault_path)
  elif draft_path.exists():
    data = json.loads(draft_path.read_text(encoding="utf-8-sig"))
  elif EXAMPLE_PROFILE.exists():
    data = json.loads(EXAMPLE_PROFILE.read_text(encoding="utf-8-sig"))
  else:
    data = {}

  draft_path.write_text(
      json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
  )
  print(f"Unlocked to {draft_path}. Edit in VS Code, then run: vault seal")


def seal_vault(
    vault_path: Path = DEFAULT_VAULT,
    draft_path: Path = DEFAULT_DRAFT,
    keep_draft: bool = False,
) -> None:
  if not draft_path.exists():
    raise FileNotFoundError(f"Draft not found: {draft_path}")
  save_encrypted_profile(draft_path, vault_path)
  if not keep_draft:
    size = draft_path.stat().st_size
    if size > 0:
      draft_path.write_bytes(os.urandom(size))
    draft_path.unlink()
  print(f"Sealed -> {vault_path}" + ("" if keep_draft else " (draft wiped)"))


def main() -> None:
  parser = argparse.ArgumentParser(
      prog="vault", description="Manage encrypted Form Copilot vault"
  )
  sub = parser.add_subparsers(dest="cmd")

  p_edit = sub.add_parser("edit", help="Decrypt vault to draft JSON for editing")
  p_edit.add_argument("--vault", type=Path, default=DEFAULT_VAULT)
  p_edit.add_argument("--draft", type=Path, default=DEFAULT_DRAFT)

  p_seal = sub.add_parser(
      "seal", help="Encrypt draft JSON into vault and wipe draft"
  )
  p_seal.add_argument("--vault", type=Path, default=DEFAULT_VAULT)
  p_seal.add_argument("--draft", type=Path, default=DEFAULT_DRAFT)
  p_seal.add_argument("--keep-draft", action="store_true")

  args = parser.parse_args()
  if args.cmd == "edit":
    edit_vault(args.vault, args.draft)
  elif args.cmd == "seal":
    seal_vault(args.vault, args.draft, keep_draft=args.keep_draft)
  else:
    src = Path(os.environ.get("PROFILE_JSON", str(DEFAULT_DRAFT)))
    save_encrypted_profile(src, DEFAULT_VAULT)
    print(f"Encrypted {src} -> {DEFAULT_VAULT}")


if __name__ == "__main__":
  main()