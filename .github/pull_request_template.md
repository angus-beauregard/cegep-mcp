## What and why

## How it was checked
- [ ] `make verify` passes
- [ ] New behaviour has a test (usually against `fake_omnivox`)
- [ ] No real names, grades, messages, sessions or captures anywhere (fixtures are synthetic)
- [ ] No new click / fill / submit / POST in the scraper (or the reviewed list in `tests/unit/test_readonly_code.py` is changed and explained)
- [ ] `python scripts/gen_docs.py` run if tools or settings changed
