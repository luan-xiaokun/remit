import python

from Module m
where not m.getFile().getRelativePath().matches("..%")
select m.getFile().getRelativePath()
