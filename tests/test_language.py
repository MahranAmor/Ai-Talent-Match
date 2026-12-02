from profileur.language import guess_language


def test_guess_language():
    assert guess_language("Ingénieur data avec une expérience dans la banque et les assurances") == "fr"
    assert guess_language("Data engineer with experience in banking and the insurance sector") == "en"
    assert guess_language("Python SQL Docker") == "en"
