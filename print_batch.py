# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compose a simplex Gutenprint job from audited, reusable page streams.

Gutenprint's ESC/P2 start_job writes through ESC ( m. Each print writes
vertical positioning, raster and the form feed. end_job writes the reset
and REMOTE1 trailer. Use the parser's offsets, never raw marker searches.
"""
from dataclasses import dataclass
import hashlib


@dataclass(frozen=True)
class Sheet:
    index: int
    start: int
    stop: int
    first: bool
    last: bool


def plan(entries, sequence, mode='auto', feeder='auto'):
    if mode not in ('auto','separate'):
        raise ValueError('Unknown batching mode')
    if not sequence or any(type(i) is not int or not 0 <= i < len(entries) for i in sequence):
        raise ValueError('Invalid print order')
    frames = [e['audit']['framing'] for e in entries]

    def compatible(left, right):
        a,b = frames[left],frames[right]
        return (mode=='auto' and feeder!='rear-slot' and a is not None and b is not None
                and a['setup']==b['setup'] and a['trailer']==b['trailer'])

    sheets=[]
    for pos,i in enumerate(sequence):
        first = pos == 0 or not compatible(sequence[pos-1],i)
        last = pos+1 == len(sequence) or not compatible(i,sequence[pos+1])
        start = 0 if first else frames[i]['start']
        stop = entries[i]['audit']['bytes'] if last else frames[i]['end']
        sheets.append(Sheet(i,start,stop,first,last))
    return sheets


def describe(sheets):
    return dict(jobs=sum(s.first for s in sheets),sheets=len(sheets),
                bytes=sum(s.stop-s.start for s in sheets),
                starts=[i+1 for i,s in enumerate(sheets) if s.first])


class ReviewedPages:
    """Bound memory, independent of copy count. Audit every distinct file
    before opening the socket. Recheck uncached reads against its digest."""
    def __init__(self,entries,targets,verify,cache_limit=128*1024*1024):
        self.cache={}
        self.targets=targets
        self.entries=entries
        for i,(entry,target) in enumerate(zip(entries,targets,strict=True)):
            data=self.checked(i)
            result=verify(data,entry)
            expected=entry['audit']
            if any(result[k]!=expected[k] for k in ('sha256','framing','bytes')):
                raise ValueError('Printer framing changed since review. Prepare the job again.')
            if len(data)<=cache_limit:
                self.cache[i]=data
                cache_limit-=len(data)

    def checked(self,i):
        if i in self.cache: return self.cache[i]
        data=self.targets[i].read_bytes()
        if hashlib.sha256(data).hexdigest()!=self.entries[i]['audit']['sha256']:
            raise ValueError('Page changed since review. Prepare the job again.')
        return data

    def payload(self,sheet):
        return memoryview(self.checked(sheet.index))[sheet.start:sheet.stop]
