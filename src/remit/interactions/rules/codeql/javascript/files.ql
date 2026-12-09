import javascript

from TopLevel t
where not t.getFile().getRelativePath().matches("..%")
select t.getFile().getRelativePath()
