"""Turning a meeting's sound into live text.

- `base.py`: what every way of hearing does
- `script.py`: gives text that's known beforehand, so nothing is sent anywhere
- `dialogue.py`: the test dialogue, with its right answers
- `choose.py`: which way a meeting gets, by `agent/settings/hearing.toml`
- `soniox.py` and `sarvam.py`: the two speech services, and `service.py` what they have in common
- `words.py`: the special words that a service should expect
- `letters.py`: writes what a service returns in English letters. Its word lists are in `spelling/`
- `score.py`: how well a service heard something whose right text is known
"""
