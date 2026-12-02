"""Validate deployment YAML against the providers' published JSON schemas."""
import json
import urllib.request
from pathlib import Path

import yaml
from jsonschema.validators import validator_for

ROOT = Path(__file__).resolve().parents[1]


def main():
    schemas = {
        'render.yaml': 'https://render.com/schema/render.yaml.json',
        'compose.yaml': 'https://raw.githubusercontent.com/compose-spec/compose-spec/main/schema/compose-spec.json',
    }
    for filename, source in schemas.items():
        with urllib.request.urlopen(source, timeout=30) as response:
            schema = json.load(response)
        validator = validator_for(schema)
        validator.check_schema(schema)
        validator(schema).validate(yaml.safe_load((ROOT / filename).read_text(encoding='utf-8')))
        print(filename + ': official schema validation OK')


if __name__ == '__main__':
    main()
