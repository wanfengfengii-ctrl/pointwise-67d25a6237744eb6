from closing.archive import ClosingRecord


def lookup_record(records, record_id):
    return ClosingRecord.from_wire(records.get(record_id))
