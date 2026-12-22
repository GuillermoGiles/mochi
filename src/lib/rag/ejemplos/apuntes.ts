// Texto de los apuntes inventados: id del archivo en lib/demo.ts → una cadena por página.
// Solo caracteres de Latin-1 (sin comillas tipográficas ni flechas), por cómo se arma el PDF.

export const APUNTES: Record<string, string[]> = {
  // UTN DS26 - C2 - Requerimientos
  f1: [
    `Requerimientos: qué son
Un requerimiento funcional describe algo que el sistema tiene que hacer: registrar un alumno, calcular un promedio, enviar un aviso. Se redacta desde el punto de vista de quien lo usa y se puede verificar con una prueba.
Un requerimiento no funcional describe una cualidad del sistema: tiempo de respuesta, disponibilidad, seguridad, facilidad de uso. "La búsqueda tiene que responder en menos de dos segundos" es no funcional. "La búsqueda tiene que ser rápida" no sirve, porque no se puede medir.`,
    `Historias de usuario
Formato: Como [rol] quiero [acción] para [beneficio]. Cada historia lleva criterios de aceptación, que son las condiciones que se revisan para darla por terminada.
Una buena historia cumple INVEST: independiente, negociable, valiosa, estimable, chica y verificable. Si no entra en una iteración se divide, y si nadie sabe estimarla hace falta investigar antes.`,
  ],
  // UTN DS26 - C4 - Patrones de Diseño
  f3: [
    `Patrones de diseño: creacionales
Singleton asegura que una clase tenga una sola instancia y da un punto de acceso global. Complica los tests, porque el estado queda compartido entre uno y otro.
Factory Method deja que las subclases decidan qué objeto crear. Conviene cuando el código que usa el objeto no tendría que saber la clase concreta.
Builder arma objetos con muchos parámetros opcionales paso a paso.`,
    `Patrones de diseño: comportamiento
Observer define una relación de uno a muchos: cuando el sujeto cambia, avisa a todos los que se suscribieron. Es la base de los eventos en las interfaces.
Strategy encapsula algoritmos intercambiables detrás de una misma interfaz. Reemplaza cadenas de if por objetos, y permite cambiar el algoritmo en ejecución.
La diferencia con State es la intención: en Strategy elige el cliente, en State el objeto cambia solo de comportamiento según su estado interno.`,
  ],
  // UTN DS26 - C6 - Bases de Datos
  f5: [
    `Bases de datos: claves y normalización
La clave primaria identifica cada fila de una tabla: no se repite y no puede ser nula. La clave foránea guarda el valor de una clave primaria de otra tabla y mantiene la integridad referencial.
Primera forma normal: cada celda tiene un solo valor, sin listas ni grupos repetidos.
Segunda forma normal: además, ningún atributo depende de solo una parte de una clave compuesta.
Tercera forma normal: además, ningún atributo depende de otro que no sea clave (dependencia transitiva).`,
    `Bases de datos: transacciones
Una transacción es un grupo de operaciones que se hace completo o no se hace. Cumple ACID: atomicidad, consistencia, aislamiento y durabilidad.
Los niveles de aislamiento, de menor a mayor, son: read uncommitted, read committed, repeatable read y serializable. Más aislamiento evita más anomalías pero permite menos operaciones a la vez.
Una lectura fantasma ocurre cuando, al repetir una consulta dentro de la misma transacción, aparecen filas nuevas que insertó otra.`,
    `Bases de datos: índices
Un índice B-tree acelera las búsquedas por igualdad y por rango a cambio de ocupar espacio y hacer más lentas las escrituras. En un índice compuesto importa el orden de las columnas: sirve para consultas que filtran por la primera, o por la primera y la segunda, pero no solo por la segunda.`,
  ],
  // UTN DS26 - C10 - Seguridad en Aplicaciones Web
  f9: [
    `Seguridad: ataques comunes
Inyección SQL: el atacante mete código en un dato que termina dentro de una consulta. Se evita con consultas parametrizadas, nunca concatenando texto.
XSS: el atacante logra que el navegador de otra persona ejecute su script. Se evita escapando lo que se muestra y con una política de seguridad de contenido (CSP).
CSRF: otro sitio hace que el navegador mande un pedido con la sesión de la víctima. Se evita con cookies SameSite y tokens por formulario.`,
    `Seguridad: contraseñas y sesiones
Las contraseñas no se guardan: se guarda un hash con sal, hecho con un algoritmo lento como Argon2 o bcrypt. La sal evita que dos contraseñas iguales tengan el mismo hash.
Una cookie de sesión tiene que ser HttpOnly, para que no la lea JavaScript, y Secure, para que viaje solo por HTTPS.`,
  ],
};
