from saathi.answer import catalog

PAGES = [
    ("https://b.in/business-banking/agri-loans", "Agri Loans", "Agri Loans\nFinancing solutions for agricultural needs"),
    ("https://b.in/business-banking/agri-loans/agri-business-credit", "Agri Business Credit", "Agri Business Credit\nCovers the complete agri value chain"),
    ("https://b.in/business-banking/agriculture-loan/tractor-loan", "Tractor Loan for Farmers", "Tractor Loan for Farmers\nEasy tractor loans for your farm"),
    ("https://b.in/personal-banking/home-loan", "Home Loan", "Home Loan\nBuy the home you want with easy EMIs"),
    ("https://b.in/personal-banking/savings-account/kisan-savings-account", "Kisan Savings Account", "Kisan Savings Account\nFor farmers"),
    ("https://b.in/support/contact-us/loans/how-do-i-apply-for-an-agri-loan", "How do I apply for an Agri Loan?", "x"),
    ("https://b.in/interest-rates/home-loan-rates", "Home Loan Interest Rates", "x"),
]
PRODUCTS = catalog.build(PAGES)


def test_catalogue_keeps_product_pages_only():
    urls = {p.url for p in PRODUCTS}
    assert not any("/support/" in u or "/interest-rates/" in u for u in urls)
    assert {p.kind for p in PRODUCTS} == {"loan", "account"}


def test_group_questions_get_a_list_of_matching_products():
    for q in ["loans for farmers", "kisaan ke liye loan", "Do you offer loans for farmers?", "What types of agri loans do you have?"]:
        kind, prods = catalog.match(q, PRODUCTS)
        assert kind == "loan" and {"Tractor Loan for Farmers", "Agri Business Credit"} <= {p.title for p in prods}, q
        assert "Home Loan" not in {p.title for p in prods}
    assert "Easy tractor loans for your farm" in catalog.render("loan", prods, "en")


def test_specific_and_aspect_questions_keep_the_normal_answer():
    for q in ["agri business loan", "home loan documents", "What is the home loan interest rate?",
              "How do I apply for an agri loan?", "home loan ke liye kaun se documents chahiye?"]:
        assert catalog.match(q, PRODUCTS) is None, q
    # a broad "tell me about loans" gets the list, each product tappable
    assert catalog.match("Tell me about loans", PRODUCTS)
