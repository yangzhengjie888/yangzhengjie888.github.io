import json
import logging
import os
from datetime import datetime

import requests
from bs4 import BeautifulSoup
from scholarly.author_parser import AuthorParser


class ScholarBlocked(Exception):
    """Google Scholar refused the request or requires human verification."""


class ProfilePages:
    """Provide pages to AuthorParser without scholarly's unbounded 403 retries."""

    def __init__(self, session):
        self.session = session

    def _get_soup(self, path):
        response = self.session.get('https://scholar.google.com' + path, timeout=(5, 20))
        if response.status_code in (403, 429):
            raise ScholarBlocked(f'Google Scholar returned HTTP {response.status_code}.')
        response.raise_for_status()
        soup = BeautifulSoup(response.text.replace('\xa0', ' '), 'html.parser')
        if soup.select_one('#gs_captcha_ccl, #recaptcha, #captcha-form, .rc-doscaptcha-body'):
            raise ScholarBlocked('Google Scholar requested a CAPTCHA.')
        return soup


def main():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s %(levelname)s %(name)s: %(message)s',
    )
    logger = logging.getLogger('citation_crawler')
    scholar_id = os.environ.get('GOOGLE_SCHOLAR_ID', '').strip()
    if not scholar_id:
        raise ValueError('GOOGLE_SCHOLAR_ID is missing or empty.')

    logger.info('Fetching Google Scholar profile, citations and publications...')
    with requests.Session() as session:
        parser = AuthorParser(ProfilePages(session))
        author = parser.get_author(scholar_id)
        parser.fill(author, sections=['basics', 'indices', 'counts', 'publications'])
    if not isinstance(author.get('citedby'), int) or author['citedby'] < 0:
        raise ValueError('Profile did not contain a valid citation count; no data written.')

    author['updated'] = str(datetime.now())
    author['publications'] = {v['author_pub_id']: v for v in author['publications']}
    shieldio_data = {
        'schemaVersion': 1,
        'label': 'citations',
        'message': str(author['citedby']),
    }
    os.makedirs('results', exist_ok=True)
    with open('results/gs_data.json', 'w', encoding='utf-8') as outfile:
        json.dump(author, outfile, ensure_ascii=False)
    with open('results/gs_data_shieldsio.json', 'w', encoding='utf-8') as outfile:
        json.dump(shieldio_data, outfile, ensure_ascii=False)
    logger.info(
        'Saved citation data: %d citations, %d publications.',
        author['citedby'], len(author['publications']),
    )


if __name__ == '__main__':
    try:
        main()
    except ScholarBlocked as error:
        logging.warning('%s Skipping this update.', error)
        raise SystemExit(75)
