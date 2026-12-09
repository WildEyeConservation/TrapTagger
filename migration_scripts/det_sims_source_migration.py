from app.models import *
from app.routes import *
from sqlalchemy import or_

batch_size = 20000
updated = 0
print('Updating detSims...')
while True:
    count = db.session.query(DetSimilarity)\
        .filter(or_(DetSimilarity.source == None, DetSimilarity.source == ''))\
        .update(
            {DetSimilarity.source: 'hotspotter'},
            synchronize_session=False,
            update_args={'mysql_limit': batch_size},
        )
    db.session.commit()
    if not count:
        break
    updated += count
    if updated % 200000 == 0 or updated == batch_size:
        print('Updated {} detSims'.format(updated))
