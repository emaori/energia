"""Synthetic browser checks. Run explicitly with the optional browser dependency."""

import argparse
import os
import re
from pathlib import Path
import shutil
import tempfile
from threading import Thread

if shutil.which('node'):
    os.environ.setdefault('PLAYWRIGHT_NODEJS_PATH',shutil.which('node'))
from playwright.sync_api import sync_playwright,expect
from energia.demo import generate_demo,demo_records,invoice_pages,pdf_bytes
from dataclasses import replace
from datetime import date
from energia.server import create_server


def run(screenshots=None):
    with tempfile.TemporaryDirectory(prefix='energia-browser-') as name:
        root=generate_demo(Path(name)/'demo')
        server=create_server(port=0,data_dir=root)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        base='http://127.0.0.1:'+str(server.server_address[1])
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(headless=True)
                page=browser.new_page(viewport={'width':1440,'height':1000})
                errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(base)
                expect(page.locator('#spend-chart svg')).to_be_visible()
                expect(page.locator('h1')).to_have_text('La tua energia, in chiaro.')
                page.locator('#desktop-nav a[href="#luce"]').click()
                page.get_by_role('link',name='Tariffe',exact=True).click()
                expect(page.locator('#tariff-chart svg')).to_be_visible()
                expect(page.locator('#tariff-metric option[value="variable"]')).to_have_text('Prezzo variabile (PUN incluso)')
                page.locator('#compare-from').select_option('luce-mar-r2')
                page.get_by_role('button',name='Confronta',exact=True).click()
                expect(page.locator('#tariff-comparison')).to_contain_text('0%')
                page.locator('#period-filter').select_option('custom')
                page.locator('#range-from').fill('2030-01');page.locator('#range-to').fill('2030-01')
                page.locator('#apply-range').click()
                expect(page.locator('#archive-count')).to_have_text('1 fattura visualizzata')
                expect(page.locator('#compare-from')).to_have_value('luce-mar-r2')
                expect(page.locator('#tariff-chart .chart-point')).to_have_count(1)
                page.locator('#desktop-nav a[href="#gas"]').click()
                page.get_by_role('link',name='Tariffe',exact=True).click()
                page.locator('#tariff-metric').select_option('index')
                page.locator('#compare-from').select_option('gas-feb')
                page.get_by_role('button',name='Confronta',exact=True).click()
                expect(page.locator('#tariff-comparison')).to_contain_text('Dato non disponibile')
                page.locator('#desktop-nav a[href="#luce"]').click()
                page.get_by_role('link',name='Tariffe',exact=True).click()
                expect(page.locator('#compare-from')).to_have_value('luce-mar-r2')
                expect(page.locator('#tariff-metric')).to_have_value('variable')
                expect(page.locator('#tariff-change-percent')).to_have_text('0%')
                expect(page.locator('#tariff-month-detail')).to_contain_text('Variazioni di gennaio 2030')
                page.locator('#period-filter').select_option('all')
                expect(page.locator('#tariff-chart .chart-point')).to_have_count(3)
                page.locator('#tariff-chart .chart-point').last.hover()
                tooltip=page.locator('#tariff-chart .chart-tooltip')
                expect(tooltip).to_be_visible()
                expect(tooltip.locator('.tooltip-comparison')).to_have_count(4)
                expect(tooltip).to_contain_text('vs mese precedente')
                expect(tooltip).to_contain_text('vs stesso mese anno prima')
                expect(tooltip).to_contain_text('Nessuna tariffa nel mese di riferimento')
                page.locator('#tariff-chart .chart-point').nth(1).click()
                expect(page.locator('#tariff-month-detail')).to_contain_text('Nessuna fattura tariffaria')
                page.locator('#tariff-chart .chart-point').nth(2).click()
                expect(page.locator('#tariff-month-detail')).to_contain_text('Variazioni di marzo 2030')
                expect(page.locator('#month-dialog')).not_to_be_visible()
                page.locator('#compare-from').select_option('luce-mar-r2')
                page.locator('#compare-to').select_option('luce-jan')
                page.get_by_role('button',name='Confronta',exact=True).click()
                expect(page.locator('#tariff-comparison-error')).to_be_visible()
                expect(page.locator('#tariff-change-percent')).to_have_text('0%')
                page.locator('#tariff-metric').select_option('fixed')
                expect(page.locator('#tariff-month-detail')).to_contain_text('Quote fisse di vendita')
                page.locator('#tariff-metric').select_option('variable')
                expect(page.locator('#page-content')).to_contain_text('Le componenti dell’offerta')
                page.get_by_role('button',name='Consulta la bolletta fonte').click()
                expect(page.locator('#month-dialog')).to_be_visible()
                expect(page.locator('#month-dialog')).to_contain_text('0,13000000')
                link=page.get_by_role('link',name='Apri PDF originale')
                response=page.request.get(base+link.get_attribute('href'))
                assert response.status==200 and response.body().startswith(b'%PDF-')
                page.get_by_role('button',name='Chiudi dettaglio').click()
                page.locator('#theme-toggle').click()
                expect(page.locator('html')).to_have_attribute('data-theme','dark')
                if screenshots:
                    Path(screenshots).mkdir(parents=True,exist_ok=True)
                    page.screenshot(path=str(Path(screenshots)/'desktop-tariffs.png'),full_page=True)
                # Synthetic observations exercise nonzero tooltip changes, including references outside the chart.
                chart_page=browser.new_page(viewport={'width':1440,'height':1000})
                chart_page.on('pageerror',lambda error:errors.append(str(error)))
                def tariff_observations(route):
                    response=route.fetch();payload=response.json()
                    sample=next(r for r in payload['tariffs'] if r['utility']=='electricity')
                    observations=[]
                    for month,variable,energy,fixed,energy_fixed,index in (
                            ('2029-03','.08','.04','10','5','.04'),
                            ('2030-02','.10','.05','12','6','.05'),
                            ('2030-03','.12','.06','15','9','.08')):
                        observations.append({**sample,'month':month,'start':month+'-01','end':month+('-28' if month.endswith('02') else '-31'),
                            'issued_on':month+'-28','invoice_id':'synthetic-'+month,'number':'SYNTH-'+month,
                            'variable':variable,'energy':energy,'fixed':fixed,'energy_fixed':energy_fixed,'index':index})
                    payload['tariffs']=observations;payload['latest']['electricity']=observations[-1]
                    route.fulfill(response=response,json=payload)
                chart_page.route('**/api/dashboard?*',tariff_observations)
                chart_page.goto(base+'/#luce/tariffe')
                chart_page.locator('#period-filter').select_option('custom')
                chart_page.locator('#range-from').fill('2030-03');chart_page.locator('#range-to').fill('2030-03')
                chart_page.locator('#apply-range').click()
                point=chart_page.locator('#tariff-chart .chart-point')
                expect(point).to_have_count(1);point.hover()
                tip=chart_page.locator('#tariff-chart .chart-tooltip')
                expect(tip.locator('.tooltip-series').first.locator('.tooltip-comparison b')).to_have_text(['+20%','+50%'])
                expect(tip.locator('.tooltip-series').nth(1).locator('.tooltip-comparison b')).to_have_text(['+20%','+50%'])
                expect(tip).to_contain_text('Febbraio 2030');expect(tip).to_contain_text('Marzo 2029')
                point.focus();expect(tip).to_be_visible();expect(point).to_have_attribute('aria-label',re.compile(r'vs mese precedente.*\+20%'))
                chart_page.locator('#tariff-metric').select_option('fixed')
                chart_page.locator('#tariff-chart .chart-point').focus()
                expect(tip.locator('.tooltip-series').first.locator('.tooltip-comparison b')).to_have_text(['+25%','+50%'])
                expect(tip.locator('.tooltip-series').nth(1).locator('.tooltip-comparison b')).to_have_text(['+50%','+80%'])
                chart_page.locator('#tariff-metric').select_option('index')
                chart_page.locator('#tariff-chart .chart-point').focus()
                expect(tip.locator('.tooltip-series')).to_have_count(1)
                expect(tip.locator('.tooltip-comparison b')).to_have_text(['+60%','+100%'])
                if screenshots:chart_page.screenshot(path=str(Path(screenshots)/'desktop-tariff-tooltip.png'),full_page=True)
                chart_page.close()
                for width in (320,390):
                    mobile=browser.new_page(viewport={'width':width,'height':844},is_mobile=True,has_touch=True)
                    mobile.on('pageerror',lambda error:errors.append(str(error)))
                    for route in ('overview','luce/tariffe','gas/bollette','discrepanze','importa','storico'):
                        mobile.goto(base+'/#'+route)
                        expect(mobile.locator('#page-content')).to_have_attribute('aria-busy','false')
                        if route=='luce/tariffe':
                            point=mobile.locator('#tariff-chart .chart-point').last
                            point.focus()
                            expect(mobile.locator('#tariff-chart .chart-tooltip')).to_be_visible()
                            expect(mobile.locator('#tariff-chart .tooltip-comparison')).to_have_count(4)
                            assert mobile.locator('#tariff-chart .chart-tooltip').evaluate('(node)=>node.getBoundingClientRect().right<=window.innerWidth')
                            point.tap()
                            expect(mobile.locator('#tariff-month-detail')).to_contain_text('Variazioni di marzo 2030')
                        assert mobile.evaluate('document.documentElement.scrollWidth<=window.innerWidth'),(width,route)
                    if screenshots:mobile.screenshot(path=str(Path(screenshots)/f'mobile-{width}.png'),full_page=True)
                    mobile.close()
                # Context exports follow the displayed summary and discrepancy filters.
                page.goto(base+'/#discrepanze')
                expect(page.locator('.discrepancy-card')).to_have_count(1)
                expect(page.locator('.discrepancy-card .comparison-item')).to_have_count(3)
                expect(page.locator('.discrepancy-sources a')).to_have_attribute('href','/api/invoices/gas-feb/pdf#page=2')
                page.locator('[data-issue-filter=month]').select_option('2030-01')
                expect(page.locator('.discrepancy-card')).to_have_count(0)
                with page.expect_download() as downloaded:
                    page.locator('#export-invoices').click()
                assert len(Path(downloaded.value.path()).read_text(encoding='utf-8-sig').splitlines())==1
                page.get_by_role('button',name='Azzera filtri',exact=True).click()
                expect(page.locator('.discrepancy-card')).to_have_count(1)
                page.goto(base+'/#luce/bollette')
                expect(page.locator('.bill-list tbody tr')).to_have_count(2)
                page.locator('#bill-sort').select_option('asc')
                page.locator('.bill-list tbody tr').first.get_by_role('button').click()
                expect(page.locator('#dialog-title')).to_have_text('V000000000001')
                page.get_by_role('button',name='Successiva nell’elenco →',exact=True).click()
                expect(page.locator('#dialog-title')).to_have_text('V000000000003')
                page.get_by_role('button',name='Chiudi dettaglio').click()
                page.locator('#bill-search').fill('gennaio')
                expect(page.locator('.bill-list tbody tr')).to_have_count(1)
                url=page.locator('#export-invoices').get_attribute('href')
                csv=page.request.get(base+url if url.startswith('/') else url).body().decode('utf-8-sig')
                assert 'V000000000001' in csv and 'V000000000003' not in csv
                page.goto(base+'/#gas/bollette')
                expect(page.locator('.bill-list tbody tr')).to_have_count(3)
                page.goto(base+'/#luce/bollette')
                expect(page.locator('#bill-search')).to_have_value('gennaio')
                # Import a new synthetic month, correct a value, compare with the original PDF.
                page.goto(base+'/#luce/spese')
                expect(page.locator('.spending-composition')).to_be_visible()
                values=page.locator('.spending-composition [data-cents]').evaluate_all('(nodes)=>nodes.map(n=>Number(n.dataset.cents))')
                assert sum(values)==6589
                expect(page.locator('#page-content')).to_contain_text('Media mensile')
                page.locator('#tv-control').click()
                expect(page.locator('#include-tv')).to_be_checked()
                values=page.locator('.spending-composition [data-cents]').evaluate_all('(nodes)=>nodes.map(n=>Number(n.dataset.cents))')
                assert sum(values)==8389
                page.locator('#tv-control').click()
                expect(page.locator('#include-tv')).not_to_be_checked()
                page.goto(base+'/#overview')
                expect(page.locator('.share-card')).to_be_visible()
                expect(page.locator('.utility-card-comparison')).to_have_count(2)
                with page.expect_download() as monthly_download:
                    page.locator('#export-invoices').click()
                assert 'Totale completo centesimi' in Path(monthly_download.value.path()).read_text(encoding='utf-8-sig')
                page.goto(base+'/#importa')
                expect(page.locator('#bill-files')).to_be_visible()
                record=demo_records()[0]
                record=replace(record,number='V000000009999',issued_on=date(2030,6,5),due_on=date(2030,6,25),
                               periods=(replace(record.periods[0],starts_on=date(2030,5,1),ends_on=date(2030,5,31)),))
                content=pdf_bytes(invoice_pages(record))
                page.locator('#bill-files').set_input_files({'name':'maggio-sintetico.pdf','mimeType':'application/pdf','buffer':content})
                page.get_by_role('button',name='Analizza bollette',exact=True).click()
                expect(page.locator('.import-file')).to_have_count(1)
                expect(page.locator('.import-file')).to_contain_text('Nuova fattura')
                expect(page.locator('.pdf-preview iframe')).to_be_visible()
                page.get_by_text('Correggi un dato estratto',exact=True).click()
                form=page.locator('.correction-form')
                form.locator('[name=field]').select_option('consumptions.0.quantity')
                form.locator('[name=value]').fill('101,0000')
                form.locator('[name=reason]').fill('Consumo verificato sul PDF sintetico per il test')
                form.get_by_role('button',name='Applica e ricontrolla').click()
                expect(page.locator('.audit-list')).to_contain_text('1 correzioni manuali registrate')
                page.locator('#accept-import-warnings').check()
                page.locator('#confirm-import').click()
                expect(page.locator('#page-content')).to_contain_text('1 nuove fatture salvate')
                response=page.request.get(base+'/api/invoices?utility=electricity')
                saved=next(r for r in response.json()['invoices'] if r['number']=='V000000009999')
                assert saved['attributes']['manual_corrections'][0]['original_value']=='100.0000'
                assert saved['consumptions'][0]['quantity']=='101.0000'
                assert page.request.get(base+saved['pdf_url']).body()==content
                if screenshots:page.screenshot(path=str(Path(screenshots)/'desktop-import-complete.png'),full_page=True)
                # Undo is explicit and the original PDF remains accessible afterwards.
                page.goto(base+'/#storico')
                page.get_by_role('button',name='Annulla importazione',exact=True).click()
                expect(page.locator('#month-dialog')).to_contain_text('I PDF e lo storico resteranno disponibili.')
                page.get_by_role('button',name='Conferma annullamento',exact=True).click()
                expect(page.locator('#month-dialog')).not_to_be_visible()
                expect(page.locator('#page-content')).to_contain_text('PDF e storico conservati')
                page.locator('#history-status').select_option('voided')
                expect(page.locator('#page-content')).to_contain_text('V000000009999')
                result=page.request.get(base+'/api/invoices/'+saved['id']).json()
                assert result['status']=='voided'
                assert page.request.get(base+saved['pdf_url']).body()==content
                if screenshots:page.screenshot(path=str(Path(screenshots)/'desktop-history.png'),full_page=True)
                # Download and restore the complete archive through the UI.
                with page.expect_download() as downloaded:
                    page.get_by_role('button',name='Scarica backup ZIP',exact=True).click()
                backup=downloaded.value
                data=Path(backup.path()).read_bytes()
                assert data.startswith(b'PK')
                page.locator('#restore-file').set_input_files({'name':'energia-synthetic.zip','mimeType':'application/zip','buffer':data})
                expect(page.locator('.backup-controls')).to_contain_text('Controlla il ripristino')
                page.get_by_role('button',name='Conferma e sostituisci archivio',exact=True).click()
                expect(page.locator('.backup-controls')).to_contain_text('Ripristino completato')
                assert page.request.get(base+saved['pdf_url']).body()==content
                if screenshots:page.screenshot(path=str(Path(screenshots)/'desktop-backup.png'),full_page=True)
                assert not errors,errors
                browser.close()
                print('Browser: desktop/mobile, independent tariff filters, PDF, theme and gaps passed')
        finally:
            server.shutdown();server.server_close();thread.join(5)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--screenshots');args=parser.parse_args()
    run(args.screenshots)
