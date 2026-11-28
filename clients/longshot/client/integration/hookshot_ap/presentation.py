"""Cosmetic item classification and labels; independent of native item grants."""
import unicodedata


def display_text(value):
    return ''.join(' ' if unicodedata.category(c) in ('Cc','Cf','Cs') else c for c in value).strip()


def owner(row, plan):
    return display_text(row.get('recipient_name') or
                        (plan['slot_name'] if row['recipient'] == plan['slot'] else f"Player {row['recipient']}"))


def model_kind(row, slot):
    if row['recipient'] == slot:
        return 'native'
    flags = row.get('item_flags')
    if flags is None:  # Old plans omit classification. Never infer it from an item name.
        return 'standard'
    if type(flags) is not int or not 0 <= flags <= 7:
        raise ValueError('Invalid Archipelago item flags')
    if flags & 1:
        return 'progression'
    if flags & 2:
        return 'standard'
    return 'junk'


def shelf_messages(row, plan, actor):
    title = display_text(row['item']) + ' for ' + owner(row, plan)
    return {actor+'_Name': title.encode('utf-8'),
            actor+'_GetCaption': (title+'\n'+str(row['price'])+' rupees').encode('utf-8')}
