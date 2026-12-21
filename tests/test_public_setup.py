"""Offline checks for installations without a separate sales agent."""
import pytest

from cscore import config, google, sales_customer, site_repository


def test_no_target_org_cannot_provision(monkeypatch, tmp_path):
    monkeypatch.setattr(site_repository, 'ORG', '')
    monkeypatch.setattr(site_repository, 'STATE', tmp_path / 'repos')
    with pytest.raises(site_repository.ProvisionError, match='CS_GITHUB_ORG'):
        site_repository.provision('ST-0001', '0123456789abcdef')
    assert not site_repository.STATE.exists()


def test_customer_lookup_only_in_configured_sheet(monkeypatch):
    monkeypatch.setattr(config, 'load', lambda required: dict(workspace='company', sales_sheet_id='sales'))
    calls = []

    def read(method, url, **kwargs):
        calls.append((method, url))
        return {'values': [['고객명', '고객 ID'], ['가상회사', 'CU-0001']]}

    monkeypatch.setattr(google, 'call', read)
    with pytest.raises(sales_customer.CustomerError):
        sales_customer.company_customer('other', '가상회사', '', [], [])
    assert calls == []
    assert sales_customer.company_customer('sales', '가상회사', '', [], []) == 'CU-0001'
    assert calls == [('GET', google.SHEETS + '/sales/values/' + google._q('고객'))]


def test_writes_use_raw_values_without_retry(monkeypatch):
    monkeypatch.setattr(config, 'load', lambda required: dict(workspace='company', sales_sheet_id='sales'))
    sent = []
    monkeypatch.setattr(google, 'call', lambda *args, **kwargs: sent.append(kwargs))
    book = sales_customer.SalesBook(sales_customer.SheetClient(), 'sales')
    book.cell(2, 1, 'CU-0001')
    book.log(2, 'CU-0001')
    assert len(sent) == 2
    assert all(x['tries'] == 1 and x['params']['valueInputOption'] == 'RAW' for x in sent)
